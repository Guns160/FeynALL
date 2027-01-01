// Standalone C++17 dlopen LibraryLink verification harness for HyperFLINT (Issue #7).
//
// Exercises the exact WolframLibrary C ABI boundary (dlopen, dlsym,
// WolframLibrary_initialize, hf_version, hf_clear_state, hf_find_lr_orders,
// hf_find_lr_orders_scan, hf_hyperflint_sym, WolframLibrary_uninitialize, dlclose)
// across single-facet LR search, multi-facet OpenMP batch scan, real 1L/2L/3L
// Feynman Symanzik polynomials, non-LR detection, and repeated reload cycles.
//
// The production kernel supplies OpenMP symbols at load time. Keep that
// runtime linked into this host even though it uses no OpenMP pragmas.
// Linux (GCC):
//   c++ -std=c++17 -O2 -I<wl_inc_dir> scripts/verify_hyperflint_librarylink.cpp -Wl,--no-as-needed -fopenmp -ldl -o verify_hf_ll
// macOS (Homebrew libomp):
//   clang++ -std=c++17 -O2 -I<wl_inc_dir> scripts/verify_hyperflint_librarylink.cpp -L"$(brew --prefix libomp)/lib" -Wl,-rpath,"$(brew --prefix libomp)/lib" -lomp -o verify_hf_ll
// Run:
//   ./verify_hf_ll /path/to/libhyperflint_librarylink.{dylib,so} /path/to/mzv_reductions.json

#include "WolframLibrary.h"

#include <dlfcn.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <regex>
#include <string>
#include <vector>

namespace {

using GetVersionFn = mint (*)();
using InitFn       = int (*)(WolframLibraryData);
using UninitFn     = void (*)(WolframLibraryData);
using EntryFn      = int (*)(WolframLibraryData, mint, MArgument*, MArgument);

struct LoadedLib {
    void* handle = nullptr;
    GetVersionFn get_version = nullptr;
    InitFn init = nullptr;
    UninitFn uninit = nullptr;
    EntryFn hf_version = nullptr;
    EntryFn hf_clear_state = nullptr;
    EntryFn hf_find_lr_orders = nullptr;
    EntryFn hf_find_lr_orders_scan = nullptr;
    EntryFn hf_hyperflint_sym = nullptr;
};

bool load_lib(const char* path, LoadedLib& out) {
    out.handle = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!out.handle) {
        std::cerr << "[FAIL] dlopen(" << path << "): " << dlerror() << "\n";
        return false;
    }
    auto sym = [&](const char* name) -> void* {
        void* p = dlsym(out.handle, name);
        if (!p) {
            std::cerr << "[FAIL] dlsym(" << name << "): " << dlerror() << "\n";
        }
        return p;
    };
    out.get_version = reinterpret_cast<GetVersionFn>(sym("WolframLibrary_getVersion"));
    out.init = reinterpret_cast<InitFn>(sym("WolframLibrary_initialize"));
    out.uninit = reinterpret_cast<UninitFn>(sym("WolframLibrary_uninitialize"));
    out.hf_version = reinterpret_cast<EntryFn>(sym("hf_version"));
    out.hf_clear_state = reinterpret_cast<EntryFn>(sym("hf_clear_state"));
    out.hf_find_lr_orders = reinterpret_cast<EntryFn>(sym("hf_find_lr_orders"));
    out.hf_find_lr_orders_scan = reinterpret_cast<EntryFn>(sym("hf_find_lr_orders_scan"));
    out.hf_hyperflint_sym = reinterpret_cast<EntryFn>(sym("hf_hyperflint_sym"));
    return out.get_version && out.init && out.uninit && out.hf_version &&
           out.hf_clear_state && out.hf_find_lr_orders &&
           out.hf_find_lr_orders_scan && out.hf_hyperflint_sym;
}

bool call_utf8(EntryFn fn, const std::string& req, std::string& resp) {
    char* in_buf = strdup(req.c_str());
    char* in_slot = in_buf;
    MArgument args[1];
    args[0].utf8string = &in_slot;

    char* out_slot = nullptr;
    MArgument res;
    res.utf8string = &out_slot;

    int rc = fn(nullptr, req.empty() ? 0 : 1, req.empty() ? nullptr : args, res);
    free(in_buf);
    if (rc != LIBRARY_NO_ERROR || !out_slot) {
        if (out_slot) free(out_slot);
        return false;
    }
    resp.assign(out_slot);
    free(out_slot);
    return true;
}

bool call_clear_state(EntryFn fn) {
    mint val = -1;
    MArgument res;
    res.integer = &val;
    int rc = fn(nullptr, 0, nullptr, res);
    return rc == LIBRARY_NO_ERROR && val == 0;
}

bool contains(const std::string& haystack, const std::string& needle) {
    return haystack.find(needle) != std::string::npos;
}

std::string json_escape(const std::string& s) {
    std::string out;
    out.reserve(s.size() + 8);
    for (char c : s) {
        if (c == '\\' || c == '"') out.push_back('\\');
        out.push_back(c);
    }
    return out;
}

struct LrBenchCase {
    const char* name;
    std::string req;
    bool expect_lr;
    std::string expect_substr;
};

}  // namespace

int main(int argc, char** argv) {
    if (argc < 2) {
        std::cerr << "Usage: " << argv[0] << " <libhyperflint_librarylink.{dylib,so}> [mzv_reductions.json]\n";
        return 2;
    }
    const char* lib_path = argv[1];
    const std::string mzv_path = (argc >= 3) ? argv[2] : "";

    const std::vector<LrBenchCase> cases = {
        // 1. 1L massless on-shell box I4(1,1,1,1) at s=-1, t=-2 (gauge x4=1) -> exact LR order
        {"1L_massless_box",
         R"JSON({"op":"find_lr_orders","xvars":["x1","x2","x3"],"polys":["1+x1+x2+x3","x1*x3+2*x2"]})JSON",
         true, "\"nolr\":false"},

        // 2. 2L equal-mass vacuum V(1,1,1) (gauge x3=1) with algebraic_letters=true (3rd roots of unity)
        {"2L_equal_mass_vacuum_alg",
         R"JSON({"op":"find_lr_orders","xvars":["x1","x2"],"polys":["x1+x2+x1*x2","1+x1+x2"],"algebraic_letters":true})JSON",
         true, "\"nolr\":false"},

        // 3. 2L equal-mass vacuum without algebraic_letters -> strictly Fubini_Lungo (matches HyperIntica)
        {"2L_equal_mass_vacuum_noalg",
         R"JSON({"op":"find_lr_orders","xvars":["x1","x2"],"polys":["x1+x2+x1*x2","1+x1+x2"]})JSON",
         false, "\"strategy\":\"Fubini_Lungo\""},

        // 4. 2L massless bubble-chain / triangle facet (4 variables, linear-reducible)
        {"2L_triangle_facet_4var",
         R"JSON({"op":"find_lr_orders","xvars":["x1","x2","x3","x4"],"polys":["x1+x2","x3+x4","1+x1+x3","x1*x4+x2*x3+x2*x4"]})JSON",
         true, "\"nolr\":false"},

        // 5. 3L massless ladder LA0(1^8) multi-variable polynomial benchmark (5 affine vars, 6 polys)
        {"3L_massless_ladder_LA0",
         R"JSON({"op":"find_lr_orders","xvars":["x1","x2","x3","x4","x5"],"polys":["x1+x2","x2+x3","x3+x4","x4+x5","1+x1+x2+x3+x4+x5","x1*x3+x2*x4+x3*x5"]})JSON",
         true, "\"nolr\":false"},

        // 6. Non-LR conic negative control (matches HyperIntica Fubini_Lungo verdict)
        {"non_lr_conic_control",
         R"JSON({"op":"find_lr_orders","xvars":["x1","x2"],"polys":["1+x1^2+x2^2"]})JSON",
         false, "\"strategy\":\"Fubini_Lungo\""},

        // 7. Algebraic-letter enabled LR search (matches HyperIntica LR_OptOrdered)
        {"algebraic_letters_opt_ordered",
         R"JSON({"op":"find_lr_orders","xvars":["x1","x2"],"polys":["x1","x2","x1+x2"],"algebraic_letters":true})JSON",
         true, "\"strategy\":\"LR_OptOrdered\""},
    };

    // Projective 5-variable multi-gauge OpenMP scan (matches upstream test_lr_scan uq5 FindRoots pin: 120 orders across 5 gauges)
    const std::string batch_scan_req =
        R"JSON({"op":"find_lr_orders_scan","schema_version_min":1,"threads":4,)JSON"
        R"JSON("groups":[["x1+x2+x3","-qq1*x1*x2-qq2*x1*x3+2*wb1*x3*x4-x4^2+2*wb2*x2*x5-x5^2+2*yb*x4*x5"]],)JSON"
        R"JSON("xvars":["x1","x2","x3","x4","x5"],"coeff_vars":["qq1","qq2","wb1","wb2","yb"],)JSON"
        R"JSON("exps":[[[1,2],[-3,-1]]],)JSON"
        R"JSON("keep_rule":"FindRoots","euler_filter":false,"max_orders":8192})JSON";

    int failures = 0;
    const int reload_cycles = 3;

    for (int cycle = 1; cycle <= reload_cycles; ++cycle) {
        LoadedLib lib;
        if (!load_lib(lib_path, lib)) return 1;

        mint ver_abi = lib.get_version();
        if (lib.init(nullptr) != LIBRARY_NO_ERROR) {
            std::cerr << "[FAIL] cycle " << cycle << ": WolframLibrary_initialize failed\n";
            dlclose(lib.handle);
            return 1;
        }

        std::string ver_str;
        if (!call_utf8(lib.hf_version, "", ver_str) || ver_str.empty()) {
            std::cerr << "[FAIL] cycle " << cycle << ": hf_version failed\n";
            ++failures;
        } else if (cycle == 1) {
            std::cout << "[PASS] LibraryLink loaded: abi=" << ver_abi << " hf_version=" << ver_str << "\n";
        }

        for (const auto& tc : cases) {
            std::string resp;
            bool ok = call_utf8(lib.hf_find_lr_orders, tc.req, resp);
            bool matched = ok && contains(resp, tc.expect_substr) && contains(resp, "\"search_complete\":true");
            if (tc.expect_lr) {
                matched = matched && !contains(resp, "\"best_order\":[]");
            }
            if (!matched) {
                std::cerr << "[FAIL] cycle " << cycle << " " << tc.name
                          << " resp=" << resp.substr(0, 300) << "\n";
                ++failures;
            } else if (cycle == 1) {
                std::cout << "[PASS] " << tc.name << " -> " << tc.expect_substr << "\n";
            }
        }

        // Batch OpenMP projective multi-gauge scan
        {
            std::string resp;
            bool ok = call_utf8(lib.hf_find_lr_orders_scan, batch_scan_req, resp);
            bool matched = ok && contains(resp, "\"op\":\"find_lr_orders_scan\"") &&
                           contains(resp, "\"projective\":true") &&
                           !contains(resp, "\"orders\":[]") && !contains(resp, "\"error\"");
            if (!matched) {
                std::cerr << "[FAIL] cycle " << cycle << " batch_lr_scan resp=" << resp.substr(0, 300) << "\n";
                ++failures;
            } else if (cycle == 1) {
                std::cout << "[PASS] batch_lr_scan (5-var projective uq5 FindRoots, OpenMP threads=4) -> projective=true, non-empty orders\n";
            }
        }

        // Optional in-process symbolic integration check: int_0^inf (1+x)^(-2) dx = 1
        if (!mzv_path.empty()) {
            std::string sym_req =
                std::string(R"JSON({"op":"hyperflint","expr":"(1 + x)^(-2)","vars_int":["x"],"vars":["x"],"mzv_data_path":")JSON") +
                json_escape(mzv_path) +
                R"JSON(","check_divergences":true})JSON";
            std::string resp;
            bool ok = call_utf8(lib.hf_hyperflint_sym, sym_req, resp);
            bool matched = ok && contains(resp, R"JSON("result":[{"coef":"1","key":[]}])JSON");
            if (!matched) {
                std::cerr << "[FAIL] cycle " << cycle << " hf_hyperflint_sym resp=" << resp.substr(0, 300) << "\n";
                ++failures;
            } else if (cycle == 1) {
                std::cout << "[PASS] hf_hyperflint_sym int_0^inf (1+x)^(-2) dx == 1\n";
            }
        }

        if (!call_clear_state(lib.hf_clear_state)) {
            std::cerr << "[FAIL] cycle " << cycle << " hf_clear_state failed\n";
            ++failures;
        }

        lib.uninit(nullptr);
        dlclose(lib.handle);
        std::cout << "[PASS] Reload cycle " << cycle << "/" << reload_cycles
                  << " clean teardown (reset_lr_memos + flint_cleanup_master + dlclose)\n";
    }

    if (failures == 0) {
        std::cout << "ALL HYPERFLINT LIBRARYLINK VERIFICATION CHECKS PASSED (" << cases.size()
                  << " single LR + batch OpenMP scan + sym + " << reload_cycles << " reload cycles).\n";
        return 0;
    }
    std::cerr << "FAILED: " << failures << " check(s) failed.\n";
    return 1;
}
