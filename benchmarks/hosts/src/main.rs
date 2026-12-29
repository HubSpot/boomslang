use anyhow::{Result, ensure};
use std::{
    io::{self, BufRead},
    time::Instant,
};
use wasmtime::{Cache, Config, Engine, Instance, Linker, Module, Store};
use wasmtime_wasi::{
    WasiCtxBuilder,
    preview1::{self, WasiP1Ctx},
};

struct Guest(Store<WasiP1Ctx>, Instance);

impl Guest {
    fn execute(&mut self, code: &str) -> Result<String> {
        let Self(store, instance) = self;
        let memory = instance.get_memory(&mut *store, "memory").unwrap();
        let alloc = instance.get_typed_func::<i32, i32>(&mut *store, "alloc")?;
        let free = instance.get_typed_func::<(i32, i32), ()>(&mut *store, "dealloc")?;
        let run = instance.get_typed_func::<(i32, i32), i32>(&mut *store, "execute")?;
        let size = code.len() as i32;
        let p = alloc.call(&mut *store, size)?;
        memory.write(&mut *store, p as usize, code.as_bytes())?;
        let status = run.call(&mut *store, (p, size))?;
        free.call(&mut *store, (p, size))?;
        let stream = if status == 0 { "stdout" } else { "stderr" };
        let n = instance
            .get_typed_func::<(), i32>(&mut *store, &format!("get_{stream}_len"))?
            .call(&mut *store, ())?;
        ensure!((1..=1024).contains(&n), "unexpected {stream} size {n}");
        let p = alloc.call(&mut *store, n)?;
        instance
            .get_typed_func::<(i32, i32), i32>(&mut *store, &format!("get_{stream}"))?
            .call(&mut *store, (p, n))?;
        let mut buf = vec![0; n as usize];
        memory.read(&mut *store, p as usize, &mut buf)?;
        free.call(store, (p, n))?;
        let output = String::from_utf8(buf)?;
        ensure!(status == 0, "{output}");
        Ok(output)
    }
}

fn main() -> Result<()> {
    let mut config = Config::new();
    config
        .epoch_interruption(true)
        .max_wasm_stack(1536 * 1024)
        .cache(Some(Cache::from_file(None)?));
    let engine = Engine::new(&config)?;
    let module = Module::from_file(&engine, std::env::args().nth(1).unwrap())?;
    let mut linker = Linker::new(&engine);
    preview1::add_to_linker_sync(&mut linker, |ctx| ctx)?;
    linker.define_unknown_imports_as_traps(&module)?;
    let create = || -> Result<Guest> {
        let mut store = Store::new(&engine, WasiCtxBuilder::new().build_p1());
        store.set_epoch_deadline(1 << 62);
        let instance = linker.instantiate(&mut store, &module)?;
        Ok(Guest(store, instance))
    };
    let mut reused = create()?;
    for line in io::stdin().lock().lines() {
        let line = line?;
        let (mode, code) = line.split_once('\t').unwrap();
        let start = Instant::now();
        let output = if mode == "fresh" {
            create()?.execute(code)?
        } else {
            reused.execute(code)?
        };
        println!("{}\t{}", start.elapsed().as_nanos(), output.trim_end());
    }
    Ok(())
}
