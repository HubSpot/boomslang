package com.hubspot.boomslang.tests;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.hubspot.boomslang.PythonExecutorFactory;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;

class ExecutorThreadsTest {

  @Test
  void itRunsAsManyTasksAtOnceAsItHasThreads() throws Exception {
    int threads = PythonExecutorFactory.DEFAULT_EXECUTOR_THREADS + 2;
    PythonExecutorFactory factory = PythonExecutorFactory
      .builder()
      .withStdlibPath(SharedTestSetup.createRootPath())
      .addHostFunctions(SharedTestSetup.defaultHostFunctions())
      .withExecutorThreads(threads)
      .build();
    CyclicBarrier allRunning = new CyclicBarrier(threads);
    ExecutorService callers = Executors.newFixedThreadPool(threads);
    try {
      List<Future<Boolean>> results = new ArrayList<>();
      for (int i = 0; i < threads; i++) {
        results.add(
          callers.submit(() ->
            factory.runOnWasmThread(() -> {
              allRunning.await(30, TimeUnit.SECONDS);
              return true;
            })
          )
        );
      }

      for (Future<Boolean> result : results) {
        assertThat(result.get(60, TimeUnit.SECONDS))
          .as("every task ran at the same time as the others")
          .isTrue();
      }
      assertThat(factory.getExecutorThreads()).isEqualTo(threads);
    } finally {
      callers.shutdownNow();
    }
  }

  @Test
  void itRejectsANonPositiveThreadCount() {
    assertThatThrownBy(() -> PythonExecutorFactory.builder().withExecutorThreads(0))
      .isInstanceOf(IllegalArgumentException.class)
      .hasMessageContaining("positive");
  }
}
