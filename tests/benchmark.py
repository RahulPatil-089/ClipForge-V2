
"""Measure elapsed time and sampled working set of the local Windows smoke suite."""
from ctypes import POINTER, Structure, WinDLL, byref, c_size_t, sizeof
from ctypes.wintypes import BOOL, DWORD, HANDLE, LONG, WCHAR
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


class ProcessEntry(Structure):
    _fields_ = [
        ("size",DWORD), ("usage",DWORD), ("pid",DWORD), ("heap",c_size_t),
        ("module",DWORD), ("threads",DWORD), ("parent",DWORD), ("priority",LONG),
        ("flags",DWORD), ("name",WCHAR*260),
    ]


class MemoryCounters(Structure):
    _fields_ = [("size",DWORD),("faults",DWORD)] + [
        (name,c_size_t) for name in ("peak_working_set","working_set","peak_paged","paged",
                                   "peak_nonpaged","nonpaged","pagefile","peak_pagefile")
    ]


kernel = WinDLL("kernel32",use_last_error=True)
psapi = WinDLL("psapi",use_last_error=True)
kernel.CreateToolhelp32Snapshot.argtypes = (DWORD,DWORD)
kernel.CreateToolhelp32Snapshot.restype = HANDLE
for member in (kernel.Process32FirstW,kernel.Process32NextW):
    member.argtypes = (HANDLE,POINTER(ProcessEntry))
    member.restype = BOOL
kernel.OpenProcess.argtypes = (DWORD,BOOL,DWORD)
kernel.OpenProcess.restype = HANDLE
kernel.CloseHandle.argtypes = (HANDLE,)
kernel.CloseHandle.restype = BOOL
psapi.GetProcessMemoryInfo.argtypes = (HANDLE,POINTER(MemoryCounters),DWORD)
psapi.GetProcessMemoryInfo.restype = BOOL


def process_tree(root):
    snapshot = kernel.CreateToolhelp32Snapshot(2,0)
    if not snapshot or snapshot == HANDLE(-1).value:
        return {root:"python.exe"}
    table = {}
    try:
        entry = ProcessEntry()
        entry.size = sizeof(entry)
        found = kernel.Process32FirstW(snapshot,byref(entry))
        while found:
            table[entry.pid] = (entry.parent,entry.name)
            found = kernel.Process32NextW(snapshot,byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    active = {root:table.get(root,(0,"python.exe"))[1]}
    while True:
        related = {pid:name for pid,(parent,name) in table.items() if parent in active and pid not in active}
        if not related:
            return active
        active.update(related)


def memory(pid):
    process = kernel.OpenProcess(0x410,False,pid)
    if not process:
        return 0
    try:
        counters = MemoryCounters()
        counters.size = sizeof(counters)
        if psapi.GetProcessMemoryInfo(process,byref(counters),counters.size):
            return counters.working_set
        return 0
    finally:
        kernel.CloseHandle(process)


def main():
    local_temp = str(ROOT / "data/temp")
    environment = dict(os.environ,TEMP=local_temp,TMP=local_temp,TMPDIR=local_temp,PYTHONUTF8="1")
    started = time.monotonic()
    peak = 0
    samples = 0
    largest = {}
    with (ROOT/"logs"/"benchmark-smoke.log").open("wb") as log:
        with subprocess.Popen([sys.executable,"-B",str(ROOT/"tests"/"smoke.py")],cwd=ROOT,env=environment,
                              stdout=log,stderr=subprocess.STDOUT) as child:
            while child.poll() is None:
                total = 0
                for pid,name in process_tree(child.pid).items():
                    current = memory(pid)
                    total += current
                    largest[name] = max(largest.get(name,0),current)
                peak = max(peak,total)
                samples += 1
                time.sleep(.25)
            if child.returncode:
                raise SystemExit("Benchmark smoke suite failed. See logs/benchmark-smoke.log.")
    summary = {
        "wall_seconds":round(time.monotonic()-started,2), "sample_count":samples,
        "peak_combined_working_set_mib":round(peak/1024**2,1),
        "largest_working_set_by_executable_mib":{name:round(value/1024**2,1) for name,value in sorted(largest.items())},
    }
    if peak == 0:
        raise SystemExit("Working set sampling yielded no readings.")
    content = json.dumps(summary,indent=2)
    (ROOT/"logs"/"benchmark.json").write_text(content+"\n",encoding="utf-8")
    print(content)


if __name__ == "__main__":
    main()
