"""Local sampling. Process sums and whole-device values are separately labeled."""
from contextlib import suppress
import os
import platform
import threading
import winreg
import psutil
import pynvml as nv

MiB = 1024**2


def hardware():
    info = {"os":platform.platform(), "python":platform.python_version(),
            "cpu":platform.processor(), "cores":psutil.cpu_count(logical=False),
            "logical_cpus":psutil.cpu_count(), "ram_mib":round(psutil.virtual_memory().total/MiB),
            "ram_free_mib":round(psutil.virtual_memory().available/MiB)}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            info["cpu"]=winreg.QueryValueEx(key,"ProcessorNameString")[0].strip()
    except OSError:
        pass
    try:
        nv.nvmlInit()
        try:
            device = nv.nvmlDeviceGetHandleByIndex(0)
            mem = nv.nvmlDeviceGetMemoryInfo(device)
            info.update(gpu=nv.nvmlDeviceGetName(device),driver=nv.nvmlSystemGetDriverVersion(),
                        vram_mib=round(mem.total/MiB),vram_free_mib=round(mem.free/MiB))
        finally:
            nv.nvmlShutdown()
    except nv.NVMLError:
        info["gpu"]="NVIDIA counters unavailable"
    return info


class Monitor:
    def __init__(self):
        self.stats = {"hardware_at_start": hardware(), "samples":0}
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.sample,daemon=True)
        self.root = psutil.Process(os.getpid())

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self,*_):
        self.done.set()
        self.thread.join(3)

    def snapshot(self):
        with self.lock:
            return self.stats.copy()

    def sample(self):
        handle = None
        initialized = False
        try:
            with suppress(nv.NVMLError):
                nv.nvmlInit()
                initialized = True
                handle = nv.nvmlDeviceGetHandleByIndex(0)
            psutil.cpu_percent()
            while not self.done.wait(.7):
                total = 0
                processes = [self.root]
                with suppress(psutil.Error, OSError):
                    processes.extend(self.root.children(recursive=True))
                for p in processes:
                    try:
                        total += p.memory_info().rss
                    except (psutil.Error, OSError):
                        continue
                values = {"app_process_tree_rss_mib":round(total/MiB),
                          "system_cpu_percent":psutil.cpu_percent(),
                          "system_ram_mib":round(psutil.virtual_memory().used/MiB)}
                if handle:
                    try:
                        values.update(device_vram_mib=round(nv.nvmlDeviceGetMemoryInfo(handle).used/MiB),
                                      device_gpu_percent=nv.nvmlDeviceGetUtilizationRates(handle).gpu)
                    except nv.NVMLError:
                        pass
                with self.lock:
                    self.stats["samples"] += 1
                    count = self.stats["samples"]
                    for key,value in values.items():
                        self.stats["peak_"+key] = max(value,self.stats.get("peak_"+key,0))
                        avg = self.stats.get("mean_"+key,0)
                        self.stats["mean_"+key] = round(avg+(value-avg)/count,3)
        finally:
            # Every successful init needs one shutdown, including a device
            # lookup failure when a driver or GPU is temporarily unavailable.
            if initialized:
                with suppress(nv.NVMLError):
                    nv.nvmlShutdown()
