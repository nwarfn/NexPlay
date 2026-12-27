#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""dxmt-swap-retry: the real CreateSwapChain (d3d11_swapchain.cpp) with stand-in types. A format number that does not
exist gets a BGRA8 chain with env.MADEIRA_SWAP_RETRY_BGRA8 = 1 and is refused without it; other formats are unchanged."""
import os, pathlib, shutil, subprocess, sys, tempfile

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import dxmt_patched

text = (dxmt_patched.root() / 'dxmt/src/d3d11/d3d11_swapchain.cpp').read_text(encoding='utf-8')
start = text.index('HRESULT\nCreateSwapChain(')
body = text[start:text.index('\n};', start) + 3]
start = text.index('WMTPixelFormat ConvertSwapChainFormat(')
convert = text[start:text.index('\n}', start) + 2]

CODE = r'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
typedef int32_t HRESULT; typedef unsigned UINT; typedef void *HWND;
#define S_OK 0
#define E_FAIL HRESULT(0x80004005)
#define E_INVALIDARG HRESULT(0x80070057)
#define DXGI_ERROR_INVALID_CALL HRESULT(0x887a0001)
#define FAILED(h) ((h) < 0)
#define IID_PPV_ARGS(p) p
#define WARN(...) ((void)0)
#define ERR(...) ((void)0)
enum DXGI_FORMAT : uint32_t { DXGI_FORMAT_UNKNOWN = 0, DXGI_FORMAT_R16G16B16A16_FLOAT = 10, DXGI_FORMAT_R10G10B10A2_UNORM = 24,
  DXGI_FORMAT_R8G8B8A8_UNORM = 28, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB = 29, DXGI_FORMAT_B8G8R8A8_UNORM = 87,
  DXGI_FORMAT_B8G8R8A8_UNORM_SRGB = 91 };
enum WMTPixelFormat { WMTPixelFormatInvalid, WMTPixelFormatBGRA8Unorm_sRGB, WMTPixelFormatBGRA8Unorm,
  WMTPixelFormatRGB10A2Unorm, WMTPixelFormatRGBA16Float };
enum { DXGI_SWAP_EFFECT_DISCARD = 0, DXGI_SWAP_EFFECT_FLIP_DISCARD = 4 };
struct DXGI_SWAP_CHAIN_DESC1 { UINT Width, Height; DXGI_FORMAT Format; UINT BufferCount; int SwapEffect; };
struct DXGI_SWAP_CHAIN_FULLSCREEN_DESC {}; struct IDXGIFactory1 {}; struct IMTLDXGIDevice {};
struct IDXGISwapChain1 { DXGI_SWAP_CHAIN_DESC1 d; void Release() { delete this; } };
template <class T> struct Com { T *p = nullptr; T **operator&() { return &p; } T *ptr() { return p; } };
struct Metal { bool supportsFXSpatialScaler() { return false; } };
struct MTLD3D11Device { HRESULT QueryInterface(IMTLDXGIDevice **) { return S_OK; } Metal GetMTLDevice() { return {}; } };
template <class T> void InitReturnPtr(T **p) { *p = nullptr; }
namespace env { std::string getEnvVar(const char *n) { auto *v = getenv(n); return v ? v : ""; } }
template <bool> struct MTLD3D11SwapChain : IDXGISwapChain1 {
  MTLD3D11SwapChain(IDXGIFactory1 *, MTLD3D11Device *, IMTLDXGIDevice *, HWND, const DXGI_SWAP_CHAIN_DESC1 *p,
                    const DXGI_SWAP_CHAIN_FULLSCREEN_DESC *, HRESULT &) { d = *p; }
};
''' + convert + '\n' + body + r'''
int main(int, char **v) {
  MTLD3D11Device dev; IDXGISwapChain1 *chain = nullptr;
  DXGI_SWAP_CHAIN_DESC1 d{1112, 832, DXGI_FORMAT(strtoul(v[1], 0, 0)), 1, 0};
  const DXGI_FORMAT asked = d.Format;
  HRESULT hr = CreateSwapChain(nullptr, &dev, nullptr, &d, nullptr, &chain);
  printf("%08x %u %ux%u %d", uint32_t(hr), chain ? uint32_t(chain->d.Format) : 0u, chain ? chain->d.Width : 0,
         chain ? chain->d.Height : 0, d.Format == asked);
}
'''
cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++')
if not cxx:
    print('SKIP: no C++ compiler')
    sys.exit(0)
bad = 0
with tempfile.TemporaryDirectory() as d:
    exe = pathlib.Path(d) / 'm'
    (pathlib.Path(d) / 'm.cpp').write_text(CODE)
    subprocess.run([cxx, '-std=c++20', '-w', str(exe) + '.cpp', '-o', str(exe)], check=True)
    for fmt, switch, want, label in (
            ('0x81460001', '1', '00000000 87 1112x832 1', 'impossible format, switch on: a BGRA8 chain of the same size'),
            ('0x81460001', '', '80070057 0 0x0 1', 'impossible format, switch off: refused'),
            ('0', '1', '80070057 0 0x0 1', 'format 0 is refused with the switch on too'),
            ('28', '1', '00000000 28 1112x832 1', 'a usual format is left alone')):
        got = subprocess.run([str(exe), fmt], env={**os.environ, 'MADEIRA_SWAP_RETRY_BGRA8': switch,
                             'DXMT_METALFX_SPATIAL_SWAPCHAIN': ''}, capture_output=True, text=True, timeout=20).stdout
        print(('PASS: ' if got == want else f'FAIL ({got}): ') + label)
        bad += got != want
sys.exit(bad)
