# Win32 Popup Watcher

Lightweight, single-file C# 5.0 background utility that watches for specific Win32 `#32770` dialogs via `SetWinEventHook` and sends standard window messages (`WM_COMMAND`, `WM_CLOSE`, or `ShowWindow`) using rules defined in `PopupRuleEngine`.

- Does **not** include third-party binaries, patch executables, inject into process memory, or modify registry keys.
- Compiles on Windows with the built-in .NET Framework 4.x `csc.exe` (no external packages).

## Build (Windows)
```powershell
C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /target:winexe /optimize+ /reference:System.Windows.Forms.dll /out:IDMWatcher.exe src\IDMWatcher.cs
```

## Run Flags
- `--mode=close` (default) — sends `WM_COMMAND` / `WM_CLOSE`
- `--mode=hide` — hides matched windows with `SW_HIDE`
- `--dry-run` — logs matches to `%TEMP%\IDMWatcher.log` without acting

## Verify (Linux / WSL)
```bash
./tools/verify.sh
```
