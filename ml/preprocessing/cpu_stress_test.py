import multiprocessing
import time
import os


def cpu_worker(duration):
    end_time = time.time() + duration

    while time.time() < end_time:
        # Controlled CPU-intensive calculation
        sum(i * i for i in range(10000))


def main():
    duration = 120  # 2 minutes

    cpu_count = multiprocessing.cpu_count()

    # Use only 50% of available CPU cores
    worker_count = max(1, cpu_count // 2)

    print("CPU stress test started")
    print(f"Available CPU cores: {cpu_count}")
    print(f"Workers: {worker_count}")
    print(f"Duration: {duration} seconds")

    processes = []

    try:
        for _ in range(worker_count):
            process = multiprocessing.Process(
                target=cpu_worker,
                args=(duration,)
            )
            process.start()
            processes.append(process)

        for process in processes:
            process.join()

    except KeyboardInterrupt:
        print("Stopping CPU stress test...")

        for process in processes:
            if process.is_alive():
                process.terminate()

    finally:
        for process in processes:
            process.join(timeout=2)

        print("CPU stress test completed")


if __name__ == "__main__":
    main()