"""One serial port (USB to RS485 adapter)."""

import os
import select

import serial

from ..clock import Clock, RealClock

BITS_PER_BYTE = 10          # start + 8 data + stop, no parity


class SerialPort:
    """pyserial opens and configures the port; reading and waiting is done on its file handle.

    Only `_wait` knows how time passes, so the simulation can replace that one method and leave
    everything else, including the kernel's serial driver, in the path.
    """

    def __init__(self, device: str, baud: int, timer: Clock | None = None):
        self.device = device
        self.baud = int(baud)
        self.byte_time = BITS_PER_BYTE / self.baud
        self.timer = timer or RealClock()
        self._buf = bytearray()
        self._ser = None
        self._tried = -1e9
        self._open()

    def _open(self) -> None:
        self._ser = serial.Serial(self.device, self.baud, bytesize=8, parity="N", stopbits=1, timeout=0, exclusive=True)
        try:
            # FTDI adapters hold data back for 16 ms unless told otherwise; that would triple the scan time.
            self._ser.set_low_latency_mode(True)
        except (OSError, ValueError, AttributeError, NotImplementedError):
            pass
        self._fd = self._ser.fileno()

    def write(self, data: bytes) -> None:
        if self._ser is None:
            self._reopen()
        view = memoryview(data)
        while view:
            view = view[os.write(self._fd, view):]

    def lost(self) -> None:
        """The adapter was pulled out: let go of the dead port. The next write looks whether it is back."""
        if self._ser is not None:
            try:
                self._ser.close()
            except OSError:
                pass
            self._ser = None
        self._buf.clear()

    def _reopen(self) -> None:
        if self.timer.now() - self._tried < 1.0:
            raise OSError(f"{self.device} is unplugged")
        self._tried = self.timer.now()
        self._open()

    def read(self, n: int, timeout: float) -> bytes:
        """Up to n bytes; returns early with fewer when the time is over."""
        end = self.timer.now() + timeout
        buf = self._buf
        while len(buf) < n:
            if self._ser is None or not self._wait(max(0.0, end - self.timer.now())):
                break
            chunk = os.read(self._fd, 256)
            if not chunk:
                raise OSError(f"{self.device} was unplugged")
            buf += chunk
        out = bytes(buf[:n])
        del buf[:n]
        return out

    def pause(self, seconds: float) -> None:
        self.timer.sleep(seconds)

    def _wait(self, timeout: float) -> bool:
        return bool(select.select([self._fd], [], [], timeout)[0])

    def close(self) -> None:
        if self._ser is not None:
            self._ser.close()
            self._ser = None
