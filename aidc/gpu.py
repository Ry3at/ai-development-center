"""Optional fixed OpenCL scorer for the first NVIDIA GPU. No project-supplied kernels."""
import ctypes as c
import subprocess

from .config import Problem
from .spec import require

KERNEL = b"""
#pragma OPENCL EXTENSION cl_khr_fp64 : enable
#pragma OPENCL FP_CONTRACT OFF
__kernel void classify(__global const double *samples, __global const double *params,
                       __global int *result, int width, int classes) {
    int row = get_global_id(0);
    int best = 0;
    double minimum = 0;
    for (int k = 0; k < classes; ++k) {
        int base = k*(2*width+1);
        double score = params[base];
        for (int f = 0; f < width; ++f) {
            double diff = samples[row*width+f] - params[base+1+f];
            score += diff*diff*params[base+1+width+f];
        }
        if (k == 0 || score < minimum) { minimum = score; best = k; }
    }
    result[row] = best;
}
"""


def status():
    try:
        proc = subprocess.run(["/usr/bin/nvidia-smi", "--query-gpu=index,name,memory.total,memory.free,utilization.gpu",
                               "--format=csv,noheader,nounits"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              stdin=subprocess.DEVNULL, env={"LC_ALL": "C"}, timeout=4, check=True, text=True)
        lines = proc.stdout.strip().splitlines()
        if len(lines) == 1:
            _, name, total, free, busy = map(str.strip, lines[0].split(","))
            return dict(name=name, total_mib=int(total), free_mib=int(free), utilization=int(busy))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


ptr, size, uint, integer, flags = c.c_void_p, c.c_size_t, c.c_uint, c.c_int, c.c_uint64


def check(code):
    require(code == 0, f"OpenCL scoring failed ({code}). Check GPU support or select CPU")


class Scorer:
    """One context per short-lived evaluation worker. Its process owns all OpenCL resources."""
    def __init__(self):
        try:
            self.lib = c.CDLL("libOpenCL.so.1")
        except OSError:
            raise Problem("OpenCL runtime unavailable. Choose CPU") from None
        devices = self.function("clGetDeviceIDs", integer, ptr, flags, uint, ptr, ptr)
        platforms = self.function("clGetPlatformIDs", integer, uint, ptr, ptr)
        info = self.function("clGetDeviceInfo", integer, ptr, uint, size, ptr, ptr)
        ids, count = (ptr*16)(), uint()
        check(platforms(16, ids, c.byref(count)))
        device = ptr()
        for platform in ids[:count.value]:
            if devices(platform, 4, 1, c.byref(device), None):
                continue
            vendor = c.create_string_buffer(256)
            check(info(device, 0x102C, len(vendor), vendor, None))  # CL_DEVICE_VENDOR
            if b"NVIDIA" in vendor.value:
                break
        else:
            raise Problem("NVIDIA OpenCL device unavailable. Choose CPU")
        ref = c.byref(device)
        self.context = self.create("clCreateContext", [ptr, uint, ptr, ptr, ptr], None, 1, ref, None, None)
        self.queue = self.create("clCreateCommandQueue", [ptr, ptr, flags], self.context, device, 0)
        source = c.c_char_p(KERNEL)
        program = self.create("clCreateProgramWithSource", [ptr, uint, ptr, ptr],
                              self.context, 1, c.byref(source), None)
        build = self.function("clBuildProgram", integer, ptr, uint, ptr, ptr, ptr, ptr)
        check(build(program, 1, ref, None, None, None))
        self.kernel = self.create("clCreateKernel", [ptr, c.c_char_p], program, b"classify")

    def function(self, name, result, *args):
        fn = getattr(self.lib, name)
        fn.restype, fn.argtypes = result, args
        return fn

    def create(self, name, types, *args):
        status_code = integer()
        fn = self.function(name, ptr, *types, ptr)
        obj = fn(*args, c.byref(status_code))
        check(status_code.value)
        return ptr(obj)

    def __call__(self, params, vectors):
        width, rows = len(vectors[0]), len(vectors)
        require(1 <= width <= 32 and 1 <= rows <= 10000 and 2 <= len(params) <= 16,
                "Invalid scoring dimensions")
        data = (c.c_double*(rows*width))(*(x for row in vectors for x in row))
        weights = (c.c_double*((2*width+1)*len(params)))(
            *(x for cls in params for x in [cls["offset"], *cls["mean"], *cls["weight"]]))
        result = (integer*rows)()
        # CL_MEM_COPY_HOST_PTR | CL_MEM_READ_ONLY for inputs, CL_MEM_WRITE_ONLY for output.
        buffers = [self.create("clCreateBuffer", [ptr, flags, size, ptr], self.context, 36, c.sizeof(a), a)
                   for a in (data, weights)]
        buffers.append(self.create("clCreateBuffer", [ptr, flags, size, ptr],
                                   self.context, 2, c.sizeof(result), None))
        bind = self.function("clSetKernelArg", integer, ptr, uint, size, ptr)
        for i, value in enumerate([*buffers, integer(width), integer(len(params))]):
            check(bind(self.kernel, i, c.sizeof(value), c.byref(value)))
        launch = self.function("clEnqueueNDRangeKernel", integer, ptr, ptr, uint, ptr, ptr, ptr, uint, ptr, ptr)
        check(launch(self.queue, self.kernel, 1, None, c.byref(size(rows)), None, 0, None, None))
        read = self.function("clEnqueueReadBuffer", integer, ptr, ptr, uint, size, size, ptr, uint, ptr, ptr)
        check(read(self.queue, buffers[2], 1, 0, c.sizeof(result), result, 0, None, None))
        return list(result)
