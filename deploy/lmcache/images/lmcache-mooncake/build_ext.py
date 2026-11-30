"""只編譯 LMCache 0.5.4 的 lmcache_mooncake 擴充,並放進已安裝的 lmcache 套件(其餘 LMCache 維持官方原樣)。"""
import glob, json, os, re, shutil, sys, sysconfig
import torch
from setuptools import setup
from torch.utils.cpp_extension import BuildExtension, CppExtension

SRC = "/opt/lmcache-src"
MC = "/opt/mooncake"
cc = json.load(open(f"{MC}/build/compile_commands.json"))
e = next(x for x in cc if "real_client.cpp" in x["file"])
incs = [os.path.normpath(i) for i in re.findall(r"-I\s*(\S+)", e["command"])]
incs += [f"{MC}/build/_deps/yalantinglibs-src/include",
         f"{MC}/build/_deps/yalantinglibs-src/include/ylt/standalone",
         f"{MC}/build/_deps/yalantinglibs-src/src/include", "/usr/local/include"]
incs = [p for i, p in enumerate(incs) if p not in incs[:i] and os.path.isdir(p)]
abi = f"-D_GLIBCXX_USE_CXX11_ABI={int(torch._C._GLIBCXX_USE_CXX11_ABI)}"
libdirs = ["/usr/local/lib"]
os.chdir(SRC)
sys.argv = ["setup.py", "build_ext", "--inplace"]
setup(name="lmcache_mooncake_only",
      ext_modules=[CppExtension(
          "lmcache.lmcache_mooncake",
          sources=["csrc/storage_backends/mooncake/pybind.cpp",
                   "csrc/storage_backends/mooncake/connector.cpp"],
          include_dirs=["csrc", "csrc/storage_backends", "csrc/storage_backends/mooncake"] + incs,
          library_dirs=libdirs, libraries=["mooncake_store"], runtime_library_dirs=libdirs,
          extra_compile_args={"cxx": [abi, "-O3", "-std=c++20", "-DYLT_ENABLE_IBV"]})],
      cmdclass={"build_ext": BuildExtension})
so = glob.glob(f"{SRC}/lmcache/lmcache_mooncake*.so")
assert len(so) == 1, so
dest = os.path.join(sysconfig.get_paths()["purelib"], "lmcache")
shutil.copy(so[0], dest)
print("installed:", os.path.join(dest, os.path.basename(so[0])))
