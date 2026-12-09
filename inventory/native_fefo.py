import ctypes
import sys
from pathlib import Path


def load_allocator():
    filenames = {"win32": "medstock_fefo.dll", "darwin": "libmedstock_fefo.dylib"}
    path = Path(__file__).resolve().parents[1] / "native" / filenames.get(sys.platform, "libmedstock_fefo.so")
    if not path.is_file():
        return None
    allocator = ctypes.CDLL(str(path)).medstock_allocate
    allocator.argtypes = [ctypes.POINTER(ctypes.c_int64), ctypes.c_size_t, ctypes.c_int64]
    allocator.restype = ctypes.c_int64
    return allocator


allocate = load_allocator()


def allocate_stock(lots, demand):
    limit = 2**63 - 1
    if allocate is None or not 0 <= demand <= limit or any(not 0 <= lot.quantity <= limit for lot in lots):
        for lot in lots:
            issued = min(lot.quantity, demand)
            lot.quantity -= issued
            demand -= issued
        return demand

    quantities = (ctypes.c_int64 * len(lots))(*(lot.quantity for lot in lots))
    remaining = allocate(quantities, len(lots), demand)
    for lot, quantity in zip(lots, quantities):
        lot.quantity = quantity
    return remaining
