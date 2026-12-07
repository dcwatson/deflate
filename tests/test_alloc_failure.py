# test that a failed (de)compressor allocation raises instead of crashing

import ctypes
import subprocess
import sys

import pytest

import deflate


def _has_allocator_hook():
    try:
        lib = ctypes.CDLL(deflate._deflate.__file__)
        return hasattr(lib, "libdeflate_set_memory_allocator")
    except OSError:
        return False


# Runs in a separate interpreter: libdeflate's allocator is global state, and
# without the fix this case crashes the process.
SCRIPT = """
import ctypes, sys
import deflate

payload = b"hello world" * 100
fmt, op = sys.argv[1], sys.argv[2]
compress = getattr(deflate, fmt + "_compress")
decompress = getattr(deflate, fmt + "_decompress")
compressed = compress(payload)

lib = ctypes.CDLL(deflate._deflate.__file__)
libc = ctypes.CDLL(None)
fail_malloc = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_size_t)(lambda size: None)
free = ctypes.CFUNCTYPE(None, ctypes.c_void_p)(lambda ptr: libc.free(ctypes.c_void_p(ptr)))
lib.libdeflate_set_memory_allocator(fail_malloc, free)

try:
    if op == "compress":
        compress(payload)
    else:
        decompress(compressed, len(payload))
except MemoryError:
    print("MemoryError")
"""


@pytest.mark.skipif(
    sys.platform == "win32", reason="needs the C library's free() via ctypes"
)
@pytest.mark.skipif(
    not _has_allocator_hook(), reason="libdeflate allocator hook not exported"
)
@pytest.mark.parametrize("op", ["compress", "decompress"])
@pytest.mark.parametrize("fmt", ["gzip", "zlib", "deflate"])
def test_allocation_failure_raises_memory_error(fmt, op):
    """libdeflate_alloc_(de)compressor() returning NULL used to be dereferenced."""
    proc = subprocess.run(
        [sys.executable, "-c", SCRIPT, fmt, op],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "MemoryError"
