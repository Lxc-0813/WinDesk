"""Native Windows Session 1 GUI primitives (ctypes only, zero external dependencies).

Provides window enumeration/focus, GDI window/screen screenshot with pure-stdlib PNG encoding,
and DPI-aware SendInput mouse/keyboard operations. Safe to import on macOS/Linux.
"""
import base64
import ctypes
import hashlib
import os
from pathlib import Path
import struct
import sys
import time
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))

BLOCKED_HOTKEYS = {
    frozenset({'ctrl', 'alt', 'delete'}),
    frozenset({'ctrl', 'alt', 'del'}),
}

VK_MAP = {
    'backspace': 0x08, 'tab': 0x09, 'enter': 0x0D, 'return': 0x0D,
    'shift': 0x10, 'ctrl': 0x11, 'control': 0x11, 'alt': 0x12,
    'esc': 0x1B, 'escape': 0x1B, 'space': 0x20,
    'pageup': 0x21, 'pagedown': 0x22, 'end': 0x23, 'home': 0x24,
    'left': 0x25, 'up': 0x26, 'right': 0x27, 'down': 0x28,
    'delete': 0x2E, 'del': 0x2E, 'win': 0x5B, 'super': 0x5B,
}
for _i in range(1, 13):
    VK_MAP[f'f{_i}'] = 0x6F + _i
for _c in 'abcdefghijklmnopqrstuvwxyz':
    VK_MAP[_c] = ord(_c.upper())
for _d in '0123456789':
    VK_MAP[_d] = ord(_d)


def normalize_hotkey(keys):
    if isinstance(keys, str):
        parts = [p.strip().lower() for p in keys.replace('-', '+').split('+') if p.strip()]
    else:
        parts = [str(p).strip().lower() for p in (keys or []) if str(p).strip()]
    canonical = ['ctrl' if p == 'control' else 'del' if p == 'delete' else p for p in parts]
    if not canonical:
        raise ValueError('快捷键不能为空')
    if frozenset(canonical) in BLOCKED_HOTKEYS:
        raise ValueError('禁止发送系统安全快捷键 (Ctrl+Alt+Delete)')
    return canonical


def _png_chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF)


def encode_png(width, height, rgb_bytes):
    """Pure-stdlib RGB 8-bit PNG encoder."""
    w, h = int(width), int(height)
    if w <= 0 or h <= 0:
        raise ValueError('图片尺寸无效')
    stride = w * 3
    if len(rgb_bytes) != stride * h:
        raise ValueError('RGB 像素长度不匹配')
    raw = bytearray()
    mv = memoryview(rgb_bytes)
    for y in range(h):
        raw.append(0)
        raw.extend(mv[y * stride:(y + 1) * stride])
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return b'\x89PNG\r\n\x1a\n' + _png_chunk(b'IHDR', ihdr) + _png_chunk(b'IDAT', idat) + _png_chunk(b'IEND', b'')


def downscale_rgb(rgb, width, height, max_width=1440):
    if not max_width or width <= max_width:
        return rgb, width, height
    new_w = int(max_width)
    new_h = max(1, int(round(height * (new_w / float(width)))))
    out = bytearray(new_w * new_h * 3)
    for ny in range(new_h):
        sy = min(height - 1, int(ny * height / new_h))
        row_src = sy * width * 3
        row_dst = ny * new_w * 3
        for nx in range(new_w):
            sx = min(width - 1, int(nx * width / new_w))
            si = row_src + sx * 3
            di = row_dst + nx * 3
            out[di:di + 3] = rgb[si:si + 3]
    return bytes(out), new_w, new_h


if os.name == 'nt':
    from ctypes import wintypes

    _user32 = ctypes.WinDLL('user32', use_last_error=True)
    _gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

    SRCCOPY = 0x00CC0020
    PW_RENDERFULLCONTENT = 0x00000002
    SW_RESTORE = 9
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    BI_RGB = 0
    DIB_RGB_COLORS = 0

    INPUT_MOUSE = 0
    INPUT_KEYBOARD = 1
    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_RIGHTDOWN = 0x0008
    MOUSEEVENTF_RIGHTUP = 0x0010
    MOUSEEVENTF_MIDDLEDOWN = 0x0020
    MOUSEEVENTF_MIDDLEUP = 0x0040
    MOUSEEVENTF_WHEEL = 0x0800
    MOUSEEVENTF_HWHEEL = 0x01000
    MOUSEEVENTF_ABSOLUTE = 0x8000
    MOUSEEVENTF_VIRTUALDESK = 0x4000
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004

    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ('dx', wintypes.LONG),
            ('dy', wintypes.LONG),
            ('mouseData', wintypes.DWORD),
            ('dwFlags', wintypes.DWORD),
            ('time', wintypes.DWORD),
            ('dwExtraInfo', ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ('wVk', wintypes.WORD),
            ('wScan', wintypes.WORD),
            ('dwFlags', wintypes.DWORD),
            ('time', wintypes.DWORD),
            ('dwExtraInfo', ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ('uMsg', wintypes.DWORD),
            ('wParamL', wintypes.WORD),
            ('wParamH', wintypes.WORD),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [('mi', MOUSEINPUT), ('ki', KEYBDINPUT), ('hi', HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [('type', wintypes.DWORD), ('u', _INPUTUNION)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ('biSize', wintypes.DWORD),
            ('biWidth', wintypes.LONG),
            ('biHeight', wintypes.LONG),
            ('biPlanes', wintypes.WORD),
            ('biBitCount', wintypes.WORD),
            ('biCompression', wintypes.DWORD),
            ('biSizeImage', wintypes.DWORD),
            ('biXPelsPerMeter', wintypes.LONG),
            ('biYPelsPerMeter', wintypes.LONG),
            ('biClrUsed', wintypes.DWORD),
            ('biClrImportant', wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [('bmiHeader', BITMAPINFOHEADER), ('bmiColors', wintypes.DWORD * 3)]

    def enable_dpi_awareness():
        try:
            _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass

    def get_current_session_id():
        sid = wintypes.DWORD(0)
        ok = _kernel32.ProcessIdToSessionId(_kernel32.GetCurrentProcessId(), ctypes.byref(sid))
        return int(sid.value) if ok else -1

    def get_screen_metrics():
        return dict(
            x=_user32.GetSystemMetrics(76),
            y=_user32.GetSystemMetrics(77),
            width=_user32.GetSystemMetrics(78) or _user32.GetSystemMetrics(0),
            height=_user32.GetSystemMetrics(79) or _user32.GetSystemMetrics(1),
            primary_width=_user32.GetSystemMetrics(0),
            primary_height=_user32.GetSystemMetrics(1),
        )

    def _process_name(pid):
        h = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return ''
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = wintypes.DWORD(512)
            if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
            return ''
        finally:
            _kernel32.CloseHandle(h)

    def list_windows(include_minimized=False):
        enable_dpi_awareness()
        fg = _user32.GetForegroundWindow()
        results = []
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, _lparam):
            if not _user32.IsWindowVisible(hwnd):
                return True
            minimized = bool(_user32.IsIconic(hwnd))
            if minimized and not include_minimized:
                return True
            length = _user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title:
                return True
            rect = wintypes.RECT()
            _user32.GetWindowRect(hwnd, ctypes.byref(rect))
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if (w <= 0 or h <= 0) and not minimized:
                return True
            pid = wintypes.DWORD(0)
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            results.append(dict(
                hwnd=int(hwnd),
                title=title[:200],
                process=_process_name(pid.value),
                x=rect.left,
                y=rect.top,
                width=w,
                height=h,
                minimized=minimized,
                active=(hwnd == fg),
            ))
            return True

        _user32.EnumWindows(WNDENUMPROC(cb), 0)
        return results

    def focus_window(hwnd):
        h = wintypes.HWND(int(hwnd))
        if not _user32.IsWindow(h):
            raise ValueError('窗口不存在')
        if _user32.IsIconic(h):
            _user32.ShowWindow(h, SW_RESTORE)
        _user32.SetForegroundWindow(h)
        return dict(ok=True, hwnd=int(hwnd))

    def capture_screenshot(hwnd=None, region=None, max_width=1440):
        enable_dpi_awareness()
        if hwnd is not None:
            h = wintypes.HWND(int(hwnd))
            if not _user32.IsWindow(h):
                raise ValueError('目标窗口不存在')
            rect = wintypes.RECT()
            _user32.GetWindowRect(h, ctypes.byref(rect))
            x, y = rect.left, rect.top
            width = max(1, rect.right - rect.left)
            height = max(1, rect.bottom - rect.top)
        elif region:
            x, y = int(region['x']), int(region['y'])
            width, height = max(1, int(region['width'])), max(1, int(region['height']))
        else:
            m = get_screen_metrics()
            x, y, width, height = 0, 0, max(1, m['primary_width']), max(1, m['primary_height'])

        src_dc = _user32.GetDC(0)
        if not src_dc:
            raise RuntimeError('无法获取屏幕 DC（确认代理运行在 Session 1 交互桌面）')
        mem_dc = _gdi32.CreateCompatibleDC(src_dc)
        bmp = _gdi32.CreateCompatibleBitmap(src_dc, width, height)
        old_bmp = _gdi32.SelectObject(mem_dc, bmp)
        try:
            captured = False
            if hwnd is not None:
                captured = bool(_user32.PrintWindow(wintypes.HWND(int(hwnd)), mem_dc, PW_RENDERFULLCONTENT))
            if not captured:
                ok = _gdi32.BitBlt(mem_dc, 0, 0, width, height, src_dc, x, y, SRCCOPY)
                if not ok:
                    raise RuntimeError('BitBlt 截图失败')
            bmi = BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = width
            bmi.bmiHeader.biHeight = -height
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 24
            bmi.bmiHeader.biCompression = BI_RGB
            row_stride = ((width * 3 + 3) // 4) * 4
            buf = ctypes.create_string_buffer(row_stride * height)
            lines = _gdi32.GetDIBits(mem_dc, bmp, 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
            if lines != height:
                raise RuntimeError('GetDIBits 读取像素失败')
            rgb = bytearray(width * height * 3)
            raw = buf.raw
            for row in range(height):
                src_off = row * row_stride
                dst_off = row * width * 3
                line_bgr = raw[src_off:src_off + width * 3]
                rgb[dst_off:dst_off + width * 3:3] = line_bgr[2::3]
                rgb[dst_off + 1:dst_off + width * 3:3] = line_bgr[1::3]
                rgb[dst_off + 2:dst_off + width * 3:3] = line_bgr[0::3]
            rgb_bytes, out_w, out_h = downscale_rgb(bytes(rgb), width, height, max_width=max_width)
            png = encode_png(out_w, out_h, rgb_bytes)
            return dict(
                mime='image/png',
                width=out_w,
                height=out_h,
                sha256=hashlib.sha256(png).hexdigest(),
                image_b64=base64.b64encode(png).decode('ascii'),
            )
        finally:
            _gdi32.SelectObject(mem_dc, old_bmp)
            _gdi32.DeleteObject(bmp)
            _gdi32.DeleteDC(mem_dc)
            _user32.ReleaseDC(0, src_dc)

    def _send_inputs(inputs):
        arr = (INPUT * len(inputs))(*inputs)
        sent = _user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
        if sent != len(inputs):
            raise RuntimeError(f'SendInput 未完整执行 ({sent}/{len(inputs)})')

    def _abs_coords(x, y):
        m = get_screen_metrics()
        vx, vy = m['x'], m['y']
        vw, vh = max(2, m['width']), max(2, m['height'])
        ax = int((int(x) - vx) * 65535 / (vw - 1))
        ay = int((int(y) - vy) * 65535 / (vh - 1))
        return max(0, min(65535, ax)), max(0, min(65535, ay))

    def _mouse_event(x, y, flags, data=0):
        ax, ay = _abs_coords(x, y)
        inp = INPUT(type=INPUT_MOUSE)
        inp.u.mi = MOUSEINPUT(dx=ax, dy=ay, mouseData=data, dwFlags=flags | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, time=0, dwExtraInfo=0)
        return inp

    def _button_flags(button):
        b = str(button or 'left').lower()
        if b == 'right':
            return MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
        if b == 'middle':
            return MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
        return MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP

    def mouse_move(x, y):
        enable_dpi_awareness()
        _send_inputs([_mouse_event(x, y, MOUSEEVENTF_MOVE)])
        return dict(ok=True, x=int(x), y=int(y))

    def mouse_click(x, y, button='left', clicks=1):
        enable_dpi_awareness()
        down, up = _button_flags(button)
        _send_inputs([_mouse_event(x, y, MOUSEEVENTF_MOVE)])
        for _ in range(max(1, min(3, int(clicks)))):
            _send_inputs([_mouse_event(x, y, down), _mouse_event(x, y, up)])
            time.sleep(0.03)
        return dict(ok=True, x=int(x), y=int(y), button=button, clicks=int(clicks))

    def mouse_drag(x1, y1, x2, y2, button='left', steps=10):
        enable_dpi_awareness()
        down, up = _button_flags(button)
        n = max(2, min(40, int(steps)))
        _send_inputs([_mouse_event(x1, y1, MOUSEEVENTF_MOVE), _mouse_event(x1, y1, down)])
        for i in range(1, n + 1):
            nx = int(x1 + (x2 - x1) * i / n)
            ny = int(y1 + (y2 - y1) * i / n)
            _send_inputs([_mouse_event(nx, ny, MOUSEEVENTF_MOVE)])
            time.sleep(0.015)
        _send_inputs([_mouse_event(x2, y2, up)])
        return dict(ok=True)

    def mouse_scroll(x, y, dx=0, dy=0):
        enable_dpi_awareness()
        ev = [_mouse_event(x, y, MOUSEEVENTF_MOVE)]
        if dy:
            ev.append(_mouse_event(x, y, MOUSEEVENTF_WHEEL, data=int(dy) & 0xFFFFFFFF))
        if dx:
            ev.append(_mouse_event(x, y, MOUSEEVENTF_HWHEEL, data=int(dx) & 0xFFFFFFFF))
        _send_inputs(ev)
        return dict(ok=True)

    def key_type(text):
        s = str(text or '')
        if len(s) > 2000:
            raise ValueError('单次文本输入上限 2000 字')
        events = []
        for ch in s:
            code = ord(ch)
            d = INPUT(type=INPUT_KEYBOARD)
            d.u.ki = KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
            u = INPUT(type=INPUT_KEYBOARD)
            u.u.ki = KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
            events.extend([d, u])
        if events:
            _send_inputs(events)
        return dict(ok=True, length=len(s))

    def _vk_for(name):
        k = str(name or '').strip().lower()
        if k not in VK_MAP:
            raise ValueError(f'不支持的按键: {name}')
        return VK_MAP[k]

    def key_press(key):
        vk = _vk_for(key)
        d = INPUT(type=INPUT_KEYBOARD)
        d.u.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
        u = INPUT(type=INPUT_KEYBOARD)
        u.u.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
        _send_inputs([d, u])
        return dict(ok=True, key=key)

    def key_hotkey(keys):
        canonical = normalize_hotkey(keys)
        vks = [_vk_for(k) for k in canonical]
        downs = []
        for vk in vks:
            d = INPUT(type=INPUT_KEYBOARD)
            d.u.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
            downs.append(d)
        ups = []
        for vk in reversed(vks):
            u = INPUT(type=INPUT_KEYBOARD)
            u.u.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
            ups.append(u)
        _send_inputs(downs + ups)
        return dict(ok=True, keys=canonical)
else:
    def enable_dpi_awareness():
        pass

    def get_current_session_id():
        return -1

    def get_screen_metrics():
        return dict(x=0, y=0, width=0, height=0, primary_width=0, primary_height=0)

    def list_windows(include_minimized=False):
        raise RuntimeError('原生 Win32 窗口控制仅在 Windows 可用')

    def focus_window(hwnd):
        raise RuntimeError('原生 Win32 窗口控制仅在 Windows 可用')

    def capture_screenshot(hwnd=None, region=None, max_width=1440):
        raise RuntimeError('原生 Win32 截图仅在 Windows 可用')

    def mouse_move(x, y):
        raise RuntimeError('原生 Win32 输入仅在 Windows 可用')

    def mouse_click(x, y, button='left', clicks=1):
        raise RuntimeError('原生 Win32 输入仅在 Windows 可用')

    def mouse_drag(x1, y1, x2, y2, button='left', steps=10):
        raise RuntimeError('原生 Win32 输入仅在 Windows 可用')

    def mouse_scroll(x, y, dx=0, dy=0):
        raise RuntimeError('原生 Win32 输入仅在 Windows 可用')

    def key_type(text):
        raise RuntimeError('原生 Win32 输入仅在 Windows 可用')

    def key_press(key):
        raise RuntimeError('原生 Win32 输入仅在 Windows 可用')

    def key_hotkey(keys):
        raise RuntimeError('原生 Win32 输入仅在 Windows 可用')
