"""Открытие установщика через Windows Shell и проверка его окна."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
from time import monotonic, sleep
from typing import Callable

from .task_runner import UserError


class ShellInfo(ct.Structure):
    """SHELLEXECUTEINFOW с полем для дескриптора дочернего процесса."""
    _fields_ = [
        ("cbSize",wt.DWORD),("fMask",wt.ULONG),("hwnd",wt.HWND),
        ("lpVerb",wt.LPCWSTR),("lpFile",wt.LPCWSTR),("lpParameters",wt.LPCWSTR),
        ("lpDirectory",wt.LPCWSTR),("nShow",ct.c_int),("hInstApp",wt.HINSTANCE),
        ("lpIDList",ct.c_void_p),("lpClass",wt.LPCWSTR),("hkeyClass",wt.HKEY),
        ("dwHotKey",wt.DWORD),("hIcon",wt.HANDLE),("hProcess",wt.HANDLE),
    ]


def _window(pid: int) -> bool:
    user = ct.WinDLL("user32",use_last_error=True)
    visible = False
    callback = ct.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    user.GetWindowThreadProcessId.argtypes = [wt.HWND,ct.POINTER(wt.DWORD)]
    user.IsWindowVisible.argtypes = [wt.HWND]
    user.EnumWindows.argtypes = [callback,wt.LPARAM]

    @callback
    def visit(handle: int, unused: int) -> bool:
        nonlocal visible
        owner = wt.DWORD()
        user.GetWindowThreadProcessId(handle,ct.byref(owner))
        visible = owner.value==pid and bool(user.IsWindowVisible(handle))
        return not visible

    user.EnumWindows(visit,0)
    return visible


def launch_exe(path: Path, check: Callable[[],None]) -> bool:
    """Запросить обычное открытие EXE с системными диалогами Windows."""
    kernel = ct.WinDLL("kernel32",use_last_error=True)
    shell = ct.WinDLL("shell32",use_last_error=True)
    ole = ct.WinDLL("ole32")
    kernel.GetProcessId.argtypes = [wt.HANDLE]
    kernel.GetProcessId.restype = wt.DWORD
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    kernel.WaitForSingleObject.argtypes = [wt.HANDLE,wt.DWORD]
    kernel.GetExitCodeProcess.argtypes = [wt.HANDLE,ct.POINTER(wt.DWORD)]
    shell.ShellExecuteExW.argtypes = [ct.POINTER(ShellInfo)]
    info = ShellInfo(cbSize=ct.sizeof(ShellInfo),fMask=0x40 | 0x100,lpVerb="open",
                     lpFile=str(path),lpDirectory=str(path.parent),nShow=1)
    initialized = ole.CoInitializeEx(None,6) in (0,1)
    try:
        check()
        if not shell.ShellExecuteExW(ct.byref(info)):
            if ct.get_last_error()==1223:
                raise UserError("Открытие установщика отменено в Windows")
            raise UserError("Windows не смогла открыть EXE. Проверьте файл и разрешения")
        if not info.hProcess:
            return False
        pid = kernel.GetProcessId(info.hProcess)
        until = monotonic()+8
        while pid and monotonic()<until:
            if _window(pid):
                return True
            if kernel.WaitForSingleObject(info.hProcess,0)==0:
                code = wt.DWORD()
                if kernel.GetExitCodeProcess(info.hProcess,ct.byref(code)) and code.value:
                    raise UserError(f"Установщик завершился с кодом {code.value}")
                break
            sleep(.12)
        return False
    finally:
        if info.hProcess:
            kernel.CloseHandle(info.hProcess)
        if initialized:
            ole.CoUninitialize()
