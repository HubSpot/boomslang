import com.hubspot.boomslang.HostBridge;
import com.hubspot.boomslang.PythonExecutorFactory;
import com.hubspot.boomslang.PythonInstance;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.file.Path;

public class HostBench {
  public static void main(String[] args) throws Exception {
    Path root = Path.of(args[0]);
    var factory = PythonExecutorFactory.builder()
        .withStdlibPath(root)
        .addExtension(HostBridge.builder()
            .withCallHandler((name, payload) -> "{}")
            .withLogHandler((level, message) -> {})
            .buildExtension())
        .build();
    if (!factory.isAotAvailable()) throw new IllegalStateException("Java AOT required");
    var input = new BufferedReader(new InputStreamReader(System.in));
    try (PythonInstance reused = factory.runOnWasmThread(() -> factory.createInstance(root))) {
      for (String line; (line = input.readLine()) != null; ) {
        String[] request = line.split("\\t", 2);
        long start = System.nanoTime();
        var result = factory.runOnWasmThread(() -> {
          if (request[0].equals("fresh")) {
            try (var guest = factory.createInstance(root)) {
              return guest.execute(request[1]);
            }
          }
          return reused.execute(request[1]);
        });
        long elapsed = System.nanoTime() - start;
        if (result.exitCode() != 0) throw new IllegalStateException(result.stderr());
        System.out.println(elapsed + "\t" + result.stdout().stripTrailing());
      }
    }
  }
}
