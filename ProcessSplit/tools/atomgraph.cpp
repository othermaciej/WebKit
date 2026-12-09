// atomgraph: atom-level reachability over Mach-O arm64 object files, with file-granularity placement.
//
// Usage: atomgraph INDIR OUTDIR [--promote-live=procs|all]
//  INDIR/objects.tsv   idx \t path \t target \t family \t kind(split|lib|free|ignore) \t prod(0/1)
//  INDIR/consumers.tsv name \t isProcess(0/1)        (order = bit index, max 16)
//  INDIR/roots.tsv     consumer \t sym|obj \t value   (obj value = object idx: every atom of it is a root)
//  INDIR/fileedges.tsv objA \t objB                   (if A is linked for c, B is linked for c)
//  INDIR/cuts.tsv      obj \t symbol                  (drop that object's references to symbol)
// Outputs (OUTDIR): reach.tsv, buckets.tsv, xrefs.tsv, weakxrefs.tsv, stats.txt
//
// Semantics:
//  * Atoms = symbol-delimited ranges of each section (N_ALT_ENTRY doesn't start an atom). Debug, eh_frame and
//    compact_unwind sections are ignored.
//  * Edges from relocations. External names resolve to a strong def (same target > production > any), else a
//    canonical weak copy.
//  * An object is "linked" for consumer c once c reaches one of its strong global atoms (or it is a root object, or
//    a file edge fires). Linking marks its file-live atoms (no-dead-strip sections/symbols, ObjC class/category
//    lists, Swift conformance records, mod_init) as reached. Reaching only weak copies doesn't link an object.
//  * Buckets: split objects get the process that links them, Shared if several, Legacy if only non-process
//    consumers do, Dead if none. lib families get one bucket for the whole family (union of processes). Then a
//    fixpoint promotes dependency objects whenever a live atom in bucket X references an object whose bucket X
//    can't depend on (process P may use P/Shared; Shared may use Shared; Legacy/free may use anything).
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <functional>
#include <tuple>
#include <iostream>
#include <map>
#include <set>
#include <regex>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

using namespace std;

struct Obj {
    string path, target, family, kind;
    bool prod = true;
    // parse results
    uint32_t firstAtom = 0, nAtoms = 0;
    vector<pair<uint32_t, uint32_t>> localEdges;      // local atom -> local atom
    vector<pair<uint32_t, string>> extRefs;           // local atom -> external name
    vector<pair<string, pair<uint32_t, bool>>> defs;  // name -> (local atom, weak)
    vector<uint8_t> atomStrong;                       // atom has a strong global symbol
    vector<uint8_t> atomFileLive;
    vector<uint8_t> atomWeakOnly;                     // atom has only weak global symbols
    vector<string> atomName;                          // first symbol name (for reporting)
    uint32_t nonExternUnhandled = 0;
    bool ok = false;
};

static vector<Obj> objs;

static bool parseObj(Obj& o) {
    int fd = open(o.path.c_str(), O_RDONLY);
    if (fd < 0) return false;
    struct stat st;
    fstat(fd, &st);
    size_t sz = st.st_size;
    if (sz < 32) { close(fd); return false; }
    const uint8_t* b = (const uint8_t*)mmap(nullptr, sz, PROT_READ, MAP_PRIVATE, fd, 0);
    close(fd);
    if (b == MAP_FAILED) return false;
    auto u32 = [&](size_t off) { uint32_t v; memcpy(&v, b + off, 4); return v; };
    auto u64 = [&](size_t off) { uint64_t v; memcpy(&v, b + off, 8); return v; };
    if (u32(0) != 0xfeedfacf) { munmap((void*)b, sz); return false; }
    uint32_t ncmds = u32(16);
    struct Sect { string seg, name; uint64_t addr, size; uint32_t offset, reloff, nreloc, flags; bool skip; };
    vector<Sect> sects;
    uint32_t symoff = 0, nsyms = 0, stroff = 0;
    size_t p = 32;
    for (uint32_t i = 0; i < ncmds; i++) {
        uint32_t cmd = u32(p), cmdsize = u32(p + 4);
        if (cmd == 0x19) {
            uint32_t nsects = u32(p + 64);
            for (uint32_t s = 0; s < nsects; s++) {
                size_t q = p + 72 + s * 80;
                Sect se;
                se.name = string((const char*)b + q, strnlen((const char*)b + q, 16));
                se.seg = string((const char*)b + q + 16, strnlen((const char*)b + q + 16, 16));
                se.addr = u64(q + 32); se.size = u64(q + 40); se.offset = u32(q + 48);
                se.reloff = u32(q + 56); se.nreloc = u32(q + 60); se.flags = u32(q + 64);
                se.skip = se.seg == "__DWARF" || se.name == "__compact_unwind" || se.name == "__eh_frame" ||
                          se.name.rfind("__debug", 0) == 0 || se.name == "__swift_ast";
                sects.push_back(se);
            }
        } else if (cmd == 0x2) {
            symoff = u32(p + 8); nsyms = u32(p + 12); stroff = u32(p + 16);
        }
        p += cmdsize;
    }
    // Symbols per section.
    struct Sym { uint64_t value; uint32_t idx; bool ext, pext, weak, nds, alt; string name; uint8_t sect; };
    vector<Sym> syms(nsyms);
    vector<vector<uint32_t>> bySect(sects.size() + 1);
    vector<int64_t> symAtom(nsyms, -1);
    for (uint32_t i = 0; i < nsyms; i++) {
        size_t q = symoff + i * 16;
        uint32_t strx = u32(q);
        uint8_t type = b[q + 4], sect = b[q + 5];
        uint16_t desc; memcpy(&desc, b + q + 6, 2);
        uint64_t val = u64(q + 8);
        Sym& s = syms[i];
        s.value = val; s.idx = i; s.ext = type & 1; s.pext = type & 0x10; s.sect = sect;
        s.weak = desc & 0x80; s.nds = desc & 0x20; s.alt = desc & 0x200;
        s.name = (const char*)b + stroff + strx;
        if (type & 0xe0) continue;  // stab
        if ((type & 0x0e) == 0x0e && sect >= 1 && sect <= sects.size()) bySect[sect].push_back(i);
    }
    // Atoms.
    vector<vector<pair<uint64_t, uint32_t>>> sectAtoms(sects.size() + 1);  // (start addr, local atom id)
    uint32_t na = 0;
    auto newAtom = [&](const string& name, bool fileLive) {
        o.atomStrong.push_back(0); o.atomFileLive.push_back(fileLive); o.atomWeakOnly.push_back(0);
        o.atomName.push_back(name);
        return na++;
    };
    for (size_t si = 1; si <= sects.size(); si++) {
        const Sect& se = sects[si - 1];
        if (se.skip) continue;
        auto& v = bySect[si];
        sort(v.begin(), v.end(), [&](uint32_t a, uint32_t c) { return syms[a].value < syms[c].value; });
        uint32_t type = se.flags & 0xff;
        bool secLive = (se.flags & 0x10000000) || type == 0x9 || type == 0x16 ||
                       se.name == "__objc_classlist" || se.name == "__objc_catlist" || se.name == "__objc_catlist2" ||
                       se.name == "__objc_nlclslist" || se.name == "__objc_nlcatlist" || se.name == "__objc_protolist" ||
                       se.name == "__objc_imageinfo" || se.name.rfind("__swift5_proto", 0) == 0 ||
                       se.name.rfind("__swift5_types", 0) == 0 || se.name == "__swift5_entry";
        if (v.empty() || syms[v[0]].value > se.addr) {
            if (se.size > 0) sectAtoms[si].push_back({se.addr, newAtom(se.seg + "," + se.name, secLive)});
        }
        for (uint32_t k : v) {
            Sym& s = syms[k];
            if (s.alt && !sectAtoms[si].empty()) { symAtom[k] = sectAtoms[si].back().second; continue; }
            if (!sectAtoms[si].empty() && sectAtoms[si].back().first == s.value) {
                symAtom[k] = sectAtoms[si].back().second;
            } else {
                sectAtoms[si].push_back({s.value, newAtom(s.name, secLive)});
                symAtom[k] = sectAtoms[si].back().second;
            }
            uint32_t a = symAtom[k];
            if (s.nds) o.atomFileLive[a] = 1;
            if (s.ext) {
                o.defs.push_back({s.name, {a, s.weak}});
                if (!s.weak) o.atomStrong[a] = 1;
                else if (!o.atomStrong[a]) o.atomWeakOnly[a] = 1;
            }
        }
    }
    for (uint32_t a = 0; a < na; a++) if (o.atomStrong[a]) o.atomWeakOnly[a] = 0;
    // Common symbols (undefined with value) act as weak defs: give them an atom.
    for (uint32_t i = 0; i < nsyms; i++) {
        Sym& s = syms[i];
        uint8_t type = b[symoff + i * 16 + 4];
        if ((type & 0xe0) == 0 && (type & 0x0e) == 0 && s.ext && s.value > 0) {
            uint32_t a = newAtom(s.name, false);
            o.atomWeakOnly[a] = 1;
            symAtom[i] = a;
            o.defs.push_back({s.name, {a, true}});
        }
    }
    auto atomAt = [&](size_t si, uint64_t addr) -> int64_t {
        auto& v = sectAtoms[si];
        if (v.empty()) return -1;
        auto it = upper_bound(v.begin(), v.end(), make_pair(addr, UINT32_MAX));
        if (it == v.begin()) return v[0].second;
        return prev(it)->second;
    };
    // Relocations.
    for (size_t si = 1; si <= sects.size(); si++) {
        const Sect& se = sects[si - 1];
        if (se.skip || se.nreloc == 0) continue;
        bool prevSub = false;
        for (uint32_t r = 0; r < se.nreloc; r++) {
            size_t q = se.reloff + r * 8;
            int32_t raddr; memcpy(&raddr, b + q, 4);
            uint32_t info = u32(q + 4);
            uint32_t symnum = info & 0xffffff;
            bool ext = (info >> 27) & 1;
            uint32_t rtype = info >> 28;
            uint32_t rlen = (info >> 25) & 3;
            if (rtype == 10) continue;            // ADDEND
            if (rtype == 1) { prevSub = true; continue; }  // SUBTRACTOR: base symbol, skip
            prevSub = false;
            int64_t from = atomAt(si, se.addr + (uint32_t)raddr);
            if (from < 0) continue;
            if (ext) {
                if (symnum >= nsyms) continue;
                Sym& s = syms[symnum];
                if (symAtom[symnum] >= 0) {
                    // Defined here. A reference to a global weak symbol may be interposed by another copy, but
                    // using the local copy is the linker's choice too.
                    o.localEdges.push_back({(uint32_t)from, (uint32_t)symAtom[symnum]});
                } else {
                    o.extRefs.push_back({(uint32_t)from, s.name});
                }
            } else {
                // Section-relative. Only pointer-sized data relocs carry the target address in place.
                if (symnum < 1 || symnum > sects.size()) continue;
                if ((rtype == 0 || rtype == 11) && rlen == 3 && se.offset) {
                    uint64_t v = u64(se.offset + (uint32_t)raddr);
                    if (rtype == 11) v &= 0xffffffffULL;
                    int64_t to = atomAt(symnum, v);
                    if (to >= 0) o.localEdges.push_back({(uint32_t)from, (uint32_t)to});
                } else {
                    o.nonExternUnhandled++;
                    // Fall back: depend on the whole target section's atoms? Too coarse; record only.
                }
            }
        }
    }
    o.nAtoms = na;
    munmap((void*)b, sz);
    o.ok = true;
    return true;
}

static vector<string> split(const string& s, char d) {
    vector<string> r; string cur; stringstream ss(s);
    while (getline(ss, cur, d)) r.push_back(cur);
    return r;
}

int main(int argc, char** argv) {
    if (argc < 3) { fprintf(stderr, "usage: atomgraph INDIR OUTDIR [--promote-live=procs|all]\n"); return 2; }
    string in = argv[1], out = argv[2];
    bool promoteAll = false;
    string whyConsumer; vector<uint32_t> whyObjs; string entriesFile; string dumpRe; string whyAtomObj, whyAtomRe;
    for (int i = 3; i < argc; i++) {
        string a = argv[i];
        if (a == "--promote-live=all") promoteAll = true;
        else if (a.rfind("--entries=", 0) == 0) entriesFile = a.substr(10);
        else if (a.rfind("--dump=", 0) == 0) dumpRe = a.substr(7);  // obj-path-substring:atom-regex
        else if (a.rfind("--why-atom=", 0) == 0) {  // --why-atom=Consumer:obj-path-substring:atom-regex
            auto c = split(a.substr(11), ':');
            whyConsumer = c[0]; whyAtomObj = c[1]; whyAtomRe = c[2];
        }
        else if (a.rfind("--why=", 0) == 0) {  // --why=Consumer:idx,idx,...
            auto c = split(a.substr(6), ':');
            whyConsumer = c[0];
            for (auto& x : split(c[1], ',')) whyObjs.push_back(stoul(x));
        }
    }
    {
        ifstream f(in + "/objects.tsv"); string line;
        while (getline(f, line)) {
            auto c = split(line, '\t');
            if (c.size() < 6) continue;
            Obj o; o.path = c[1]; o.target = c[2]; o.family = c[3]; o.kind = c[4]; o.prod = c[5] == "1";
            objs.push_back(move(o));
        }
    }
    vector<string> consumers; vector<bool> isProc;
    {
        ifstream f(in + "/consumers.tsv"); string line;
        while (getline(f, line)) { auto c = split(line, '\t'); consumers.push_back(c[0]); isProc.push_back(c[1] == "1"); }
    }
    size_t NC = consumers.size();
    uint16_t procMask = 0;
    for (size_t i = 0; i < NC; i++) if (isProc[i]) procMask |= 1 << i;
    fprintf(stderr, "parsing %zu objects\n", objs.size());
    {
        atomic<size_t> next{0};
        vector<thread> th;
        for (unsigned t = 0; t < thread::hardware_concurrency(); t++)
            th.emplace_back([&] { for (size_t i; (i = next++) < objs.size();) if (objs[i].kind != "ignore") parseObj(objs[i]); });
        for (auto& t : th) t.join();
    }
    // Global atom ids.
    uint32_t NA = 0;
    for (auto& o : objs) { o.firstAtom = NA; NA += o.nAtoms; }
    vector<uint32_t> atomObj(NA);
    for (uint32_t i = 0; i < objs.size(); i++) for (uint32_t a = 0; a < objs[i].nAtoms; a++) atomObj[objs[i].firstAtom + a] = i;
    fprintf(stderr, "%u atoms\n", NA);
    // Global per-atom arrays and per-object atom lists (objects can be split into virtual objects).
    vector<uint8_t> gStrong(NA), gFileLive(NA), gWeakOnly(NA);
    vector<string> gName(NA);
    vector<vector<uint32_t>> objAtoms(objs.size());
    for (uint32_t i = 0; i < objs.size(); i++) {
        auto& o = objs[i];
        for (uint32_t a = 0; a < o.nAtoms; a++) {
            uint32_t g = o.firstAtom + a;
            gStrong[g] = o.atomStrong[a]; gFileLive[g] = o.atomFileLive[a]; gWeakOnly[g] = o.atomWeakOnly[a];
            gName[g] = move(o.atomName[a]);
            objAtoms[i].push_back(g);
        }
    }
    // File splits: objIdx \t regex over atom names \t virtual name. Matching atoms move to a new virtual object.
    {
        ifstream f(in + "/splits.tsv"); string line;
        while (getline(f, line)) {
            auto c = split(line, '\t');
            if (c.size() < 3) continue;
            uint32_t oi = stoul(c[0]);
            regex re(c[1]);
            Obj v; v.path = objs[oi].path + "#" + c[2]; v.target = objs[oi].target; v.family = objs[oi].family;
            v.kind = objs[oi].kind; v.prod = objs[oi].prod; v.ok = true;
            uint32_t vi = objs.size();
            vector<uint32_t> keep, moved;
            for (uint32_t g : objAtoms[oi]) (regex_search(gName[g], re) ? moved : keep).push_back(g);
            objAtoms[oi] = keep;
            for (uint32_t g : moved) atomObj[g] = vi;
            objs.push_back(move(v));
            objAtoms.push_back(moved);
            fprintf(stderr, "split %s: %zu atoms -> %s\n", objs[oi].path.c_str(), moved.size(), c[2].c_str());
        }
    }
    // Global symbol table.
    struct Def { uint32_t atom; uint32_t obj; bool weak; };
    unordered_map<string, vector<Def>> gdefs;
    gdefs.reserve(8000000);
    for (uint32_t i = 0; i < objs.size(); i++) {
        auto& o = objs[i];
        if (o.kind == "ignore") continue;
        for (auto& d : o.defs) gdefs[d.first].push_back({o.firstAtom + d.second.first, i, d.second.second});
    }
    // Cuts.
    // Weak definitions that no PCH object provides are genuine out-of-line definitions (templates defined in a
    // .cpp, explicit instantiations): reaching them must link their object. Weak copies that a PCH object also
    // provides are just header inlines (each TU of a non-PCH-codegen build emits its own), so they don't.
    vector<uint8_t> gWeakLinks(NA, 0);
    {
        for (auto& [name, v] : gdefs) {
            bool pch = false, anyStrong = false;
            for (auto& d : v) {
                const string& pp = objs[d.obj].path;
                // PCH objects and Swift objects (which emit the C++ inlines they import) only carry header inlines.
                if (pp.find("_pch") != string::npos || pp.find("cmake_pch") != string::npos
                    || (pp.size() > 8 && pp.compare(pp.size() - 8, 8, ".swift.o") == 0)) pch = true;
                if (!d.weak) anyStrong = true;
            }
            // Header inlines show up weak in many objects; a genuine out-of-line weak definition has one provider.
            if (pch || anyStrong || v.size() != 1) continue;
            for (auto& d : v) gWeakLinks[d.atom] = 1;
        }
    }
    // Cuts: obj \t symbol \t mask of consumers for which the edge is disabled (realized as a weak import).
    unordered_map<uint32_t, unordered_map<string, uint16_t>> cuts;
    {
        ifstream f(in + "/cuts.tsv"); string line;
        while (getline(f, line)) {
            auto c = split(line, '\t');
            if (c.size() >= 3) cuts[stoul(c[0])][c[1]] |= (uint16_t)stoul(c[2]);
        }
    }
    auto resolve = [&](uint32_t from, const string& name) -> int64_t {
        auto it = gdefs.find(name);
        if (it == gdefs.end()) return -1;
        auto& v = it->second;
        const Obj& fo = objs[from];
        const Def* best = nullptr; int bestScore = -1;
        for (auto& d : v) {
            const Obj& to = objs[d.obj];
            int s = (!d.weak ? 8 : 0) + (to.target == fo.target ? 4 : 0) + (to.prod ? 2 : 0) + (to.family == fo.family ? 1 : 0);
            if (s > bestScore) { bestScore = s; best = &d; }
        }
        return best->atom;
    };
    // Edges (CSR).
    vector<uint64_t> deg(NA + 1, 0);
    struct E { uint32_t from, to; uint16_t cut; };
    vector<E> edges;
    size_t unresolved = 0;
    for (uint32_t i = 0; i < objs.size(); i++) {
        auto& o = objs[i];
        for (auto& e : o.localEdges) edges.push_back({o.firstAtom + e.first, o.firstAtom + e.second, 0});
        auto cit = cuts.find(i);
        for (auto& e : o.extRefs) {
            uint16_t cm = 0;
            if (cit != cuts.end()) {
                auto it2 = cit->second.find(e.second);
                if (it2 != cit->second.end()) cm = it2->second;
            }
            int64_t t = resolve(i, e.second);
            if (t < 0) { unresolved++; continue; }
            edges.push_back({o.firstAtom + e.first, (uint32_t)t, cm});
        }
    }
    sort(edges.begin(), edges.end(), [](const E& a, const E& b) { return a.from != b.from ? a.from < b.from : a.to < b.to; });
    {
        size_t w = 0;
        for (size_t r = 0; r < edges.size(); r++) {
            if (w > 0 && edges[w - 1].from == edges[r].from && edges[w - 1].to == edges[r].to) edges[w - 1].cut &= edges[r].cut;
            else edges[w++] = edges[r];
        }
        edges.resize(w);
    }
    vector<uint64_t> off(NA + 1, 0);
    for (auto& e : edges) off[e.from + 1]++;
    for (uint32_t a = 0; a < NA; a++) off[a + 1] += off[a];
    vector<uint32_t> adj(edges.size());
    vector<uint16_t> adjCut(edges.size());
    for (size_t k = 0; k < edges.size(); k++) { adj[k] = edges[k].to; adjCut[k] = edges[k].cut; }
    fprintf(stderr, "%zu edges, %zu unresolved external refs (system)\n", edges.size(), unresolved);
    if (!dumpRe.empty()) {
        auto c = split(dumpRe, ':');
        regex re(c[1]);
        for (uint32_t i = 0; i < objs.size(); i++) {
            if (objs[i].path.find(c[0]) == string::npos) continue;
            for (uint32_t g : objAtoms[i]) {
                if (!regex_search(gName[g], re)) continue;
                printf("ATOM %s :: %s\n", objs[i].path.substr(objs[i].path.rfind('/') + 1).c_str(), gName[g].c_str());
                for (uint64_t k = off[g]; k < off[g + 1]; k++) {
                    uint32_t t = adj[k]; auto& to = objs[atomObj[t]];
                    printf("    -> %-40s %s%s\n", to.path.substr(to.path.rfind('/') + 1).c_str(), gName[t].substr(0, 160).c_str(), gWeakOnly[t] ? " [weak]" : "");
                }
            }
        }
        return 0;
    }
    // File edges and roots.
    vector<vector<uint32_t>> fileEdges(objs.size());
    {
        ifstream f(in + "/fileedges.tsv"); string line;
        while (getline(f, line)) { auto c = split(line, '\t'); if (c.size() >= 2) fileEdges[stoul(c[0])].push_back(stoul(c[1])); }
    }
    vector<vector<uint32_t>> rootAtoms(NC);
    vector<vector<uint32_t>> rootObjs(NC);
    map<string, size_t> cidx;
    for (size_t i = 0; i < NC; i++) cidx[consumers[i]] = i;
    size_t missingRoots = 0;
    {
        ifstream f(in + "/roots.tsv"); string line;
        while (getline(f, line)) {
            auto c = split(line, '\t');
            if (c.size() < 3 || !cidx.count(c[0])) continue;
            size_t ci = cidx[c[0]];
            if (c[1] == "obj") rootObjs[ci].push_back(stoul(c[2]));
            else {
                auto it = gdefs.find(c[2]);
                if (it == gdefs.end()) { missingRoots++; continue; }
                for (auto& d : it->second) if (!d.weak || it->second.size() == 1) rootAtoms[ci].push_back(d.atom);
            }
        }
    }
    fprintf(stderr, "%zu root symbols not defined anywhere\n", missingRoots);
    // Entry-edge analysis spec: consumer \t regex of forbidden object paths.
    vector<vector<uint8_t>> forbidden(NC);
    if (!entriesFile.empty()) {
        ifstream f(entriesFile); string line;
        while (getline(f, line)) {
            auto c = split(line, '\t');
            if (c.size() < 2 || !cidx.count(c[0])) continue;
            size_t ci = cidx[c[0]];
            regex re(c[1]);
            if (forbidden[ci].empty()) forbidden[ci].assign(objs.size(), 0);
            for (uint32_t i = 0; i < objs.size(); i++) if (regex_search(objs[i].path, re)) forbidden[ci][i] = 1;
        }
    }
    FILE* entriesOut = entriesFile.empty() ? nullptr : fopen((out + "/entries.txt").c_str(), "w");
    // Reachability.
    vector<uint16_t> reach(NA, 0);
    vector<uint16_t> linked(objs.size(), 0);
    // why-tracing: parent[a] = previous atom; UINT32_MAX-1 = root; for file-live atoms: parent = linking atom
    vector<uint32_t> parent;
    vector<string> parentKind;
    vector<vector<pair<uint32_t, uint32_t>>> crossings(NC);
    for (size_t c = 0; c < NC; c++) {
        uint16_t bit = 1 << c;
        bool doEntries = !forbidden[c].empty();
        bool trace = consumers[c] == whyConsumer || doEntries;
        vector<uint32_t> order;
        if (trace) parent.assign(NA, UINT32_MAX);
        uint32_t cur = UINT32_MAX - 1;
        vector<uint32_t> stack;
        function<void(uint32_t)> link = [&](uint32_t oi) {
            if (linked[oi] & bit) return;
            linked[oi] |= bit;
            auto& o = objs[oi];
            (void)o;
            for (uint32_t g : objAtoms[oi])
                if (gFileLive[g] && !(reach[g] & bit)) {
                    reach[g] |= bit; stack.push_back(g);
                    if (trace) parent[g] = cur;
                }
            for (uint32_t t : fileEdges[oi]) {
                if (trace && !(linked[t] & bit) && !objAtoms[t].empty()) {
                    if (parent[objAtoms[t][0]] == UINT32_MAX) parent[objAtoms[t][0]] = cur;
                }
                link(t);
            }
        };
        auto visit = [&](uint32_t a) {
            if (reach[a] & bit) return;
            reach[a] |= bit; stack.push_back(a);
            if (trace) parent[a] = cur;
        };
        for (uint32_t oi : rootObjs[c]) {
            auto& o = objs[oi];
            (void)o;
            for (uint32_t g : objAtoms[oi]) visit(g);
            link(oi);
        }
        for (uint32_t a : rootAtoms[c]) visit(a);
        while (!stack.empty()) {
            uint32_t a = stack.back(); stack.pop_back();
            cur = a;
            if (doEntries) order.push_back(a);
            uint32_t oi = atomObj[a];
            if (gStrong[a] || gWeakLinks[a]) link(oi);
            for (uint64_t k = off[a]; k < off[a + 1]; k++) {
                if (adjCut[k] & bit) { crossings[c].push_back({a, adj[k]}); continue; }
                visit(adj[k]);
            }
        }
        if (trace && !whyAtomRe.empty() && consumers[c] == whyConsumer) {
            regex re(whyAtomRe);
            for (uint32_t oi = 0; oi < objs.size(); oi++) {
                if (objs[oi].path.find(whyAtomObj) == string::npos) continue;
                for (uint32_t g : objAtoms[oi]) {
                    if (!regex_search(gName[g], re)) continue;
                    bool reached = parent[g] != UINT32_MAX;
                    printf("WHYATOM %s %s %s :: %s\n", consumers[c].c_str(), reached ? "REACHED" : "unreached",
                           objs[oi].path.substr(objs[oi].path.rfind('/') + 1).c_str(), gName[g].c_str());
                    if (!reached) continue;
                    vector<uint32_t> chain;
                    for (int64_t a = g; a >= 0 && a < (int64_t)NA && chain.size() < 100000;) {
                        chain.push_back(a);
                        uint32_t p = parent[a];
                        if (p >= UINT32_MAX - 1) break;
                        a = p;
                    }
                    reverse(chain.begin(), chain.end());
                    uint32_t lastObj = UINT32_MAX;
                    for (uint32_t a : chain) {
                        if (atomObj[a] == lastObj) continue;
                        lastObj = atomObj[a];
                        auto& ob = objs[lastObj];
                        printf("   %-48s %s\n", ob.path.substr(ob.path.rfind('/') + 1).c_str(), gName[a].substr(0, 150).c_str());
                    }
                }
            }
        }
        if (trace) {
            for (uint32_t wo : whyObjs) {
                auto& o = objs[wo];
                int64_t start = -1;
                for (uint32_t g : objAtoms[wo]) if (parent[g] != UINT32_MAX) { start = g; break; }
                printf("WHY %s obj %u %s\n", consumers[c].c_str(), wo, o.path.c_str());
                vector<uint32_t> chain;
                for (int64_t a = start; a >= 0 && a < (int64_t)NA && chain.size() < 100000;) {
                    chain.push_back(a);
                    uint32_t p = parent[a];
                    if (p >= UINT32_MAX - 1) break;
                    a = p;
                }
                reverse(chain.begin(), chain.end());
                uint32_t lastObj = UINT32_MAX;
                for (uint32_t a : chain) {
                    uint32_t oa = atomObj[a];
                    if (oa == lastObj) continue;
                    lastObj = oa;
                    auto& ob = objs[oa];
                    const string& nm = gName[a];
                    printf("   %-48s %s%s\n", ob.path.substr(ob.path.rfind('/') + 1).c_str(), nm.substr(0, 150).c_str(),
                           gWeakOnly[a] ? " [weak]" : "");
                }
            }
        }
        if (doEntries) {
            vector<uint32_t> sub(NA, 0);
            for (size_t k = order.size(); k-- > 0;) {
                uint32_t a = order[k];
                if (forbidden[c][atomObj[a]] && (linked[atomObj[a]] & bit)) sub[a] += 1;
                uint32_t p = parent[a];
                if (p < UINT32_MAX - 1) sub[p] += sub[a];
            }
            vector<pair<uint32_t, uint32_t>> ent;  // (subtree forbidden atoms, atom)
            vector<uint8_t> fanc(NA, 0);  // has a forbidden (linked) ancestor
            auto isF = [&](uint32_t a) { return forbidden[c][atomObj[a]] && (linked[atomObj[a]] & bit); };
            for (uint32_t a : order) {
                uint32_t p = parent[a];
                if (p < UINT32_MAX - 1) fanc[a] = fanc[p] || isF(p);
            }
            for (uint32_t a : order) {
                if (!isF(a) || fanc[a]) continue;
                ent.push_back({sub[a], a});
            }
            sort(ent.rbegin(), ent.rend());
            size_t totalF = 0; set<uint32_t> fobjs;
            for (uint32_t a : order) if (forbidden[c][atomObj[a]] && (linked[atomObj[a]] & bit)) { totalF++; fobjs.insert(atomObj[a]); }
            fprintf(entriesOut, "== %s: %zu forbidden atoms reached in %zu objects; top entry edges:\n", consumers[c].c_str(), totalF, fobjs.size());
            auto nm = [&](uint32_t a) {
                auto& ob = objs[atomObj[a]];
                return ob.path.substr(ob.path.rfind('/') + 1) + " :: " + gName[a].substr(0, 140);
            };
            for (size_t k = 0; k < ent.size() && k < 60; k++) {
                uint32_t a = ent[k].second, p = parent[a];
                fprintf(entriesOut, "%8u  %s\n          <- %s\n", ent[k].first, nm(a).c_str(), p < UINT32_MAX - 1 ? nm(p).c_str() : "<root>");
            }
        }
        size_t nl = 0; for (auto l : linked) if (l & bit) nl++;
        fprintf(stderr, "consumer %s: %zu objects linked\n", consumers[c].c_str(), nl);
    }
    {
        ofstream f(out + "/crossings.tsv");
        f << "consumer\tfrom_obj\tfrom_atom\tto_obj\tto_sym\n";
        for (size_t c = 0; c < NC; c++) {
            sort(crossings[c].begin(), crossings[c].end());
            crossings[c].erase(unique(crossings[c].begin(), crossings[c].end()), crossings[c].end());
            for (auto& [a, b] : crossings[c]) {
                auto& fo = objs[atomObj[a]]; auto& to = objs[atomObj[b]];
                f << consumers[c] << "\t" << fo.path.substr(fo.path.rfind('/') + 1) << "\t" << gName[a].substr(0, 200) << "\t"
                  << to.path.substr(to.path.rfind('/') + 1) << "\t" << gName[b].substr(0, 200) << "\n";
            }
        }
    }
    // Buckets. Encoding: 0..NC-1 = process index, SHARED, LEGACY, DEAD, FREE.
    const int SHARED = 100, LEGACY = 101, DEAD = 102, FREE = 103;
    auto bucketFromMask = [&](uint16_t m) -> int {
        uint16_t pm = m & procMask;
        if (pm) return __builtin_popcount(pm) == 1 ? __builtin_ctz(pm) : SHARED;
        return m ? LEGACY : DEAD;
    };
    vector<int> bucket(objs.size(), FREE), initial(objs.size(), FREE);
    map<string, uint16_t> famMask;
    for (uint32_t i = 0; i < objs.size(); i++) if (objs[i].kind == "lib") famMask[objs[i].family] |= linked[i];
    for (uint32_t i = 0; i < objs.size(); i++) {
        auto& o = objs[i];
        if (o.kind == "split") bucket[i] = bucketFromMask(linked[i]);
        else if (o.kind == "lib") { int bb = bucketFromMask(famMask[o.family]); bucket[i] = bb == DEAD ? LEGACY : bb; }
        initial[i] = bucket[i];
    }
    auto allowed = [&](int x, int y) {
        if (x == FREE || x == LEGACY || y == FREE) return true;
        if (x == y) return true;
        if (y == SHARED) return true;
        return false;
    };
    auto join = [&](int y, int x) -> int {  // new bucket for dep currently y, needed by x
        if (y == LEGACY || y == DEAD) return x;
        if (y == x) return y;
        return SHARED;
    };
    uint16_t liveMask = promoteAll ? 0xffff : procMask;
    vector<pair<uint32_t, string>> promoter(objs.size(), {UINT32_MAX, ""});
    bool changed = true; int rounds = 0;
    while (changed) {
        changed = false; rounds++;
        for (uint32_t a = 0; a < NA; a++) {
            if (!(reach[a] & liveMask)) continue;
            uint32_t oi = atomObj[a];
            int x = bucket[oi];
            if (x == FREE || x == LEGACY || x == DEAD) continue;
            // Split binaries weak-import "upward" references (safe by transitivity of reachability); only
            // non-split libraries, whose link lines we don't change, force their dependencies down.
            if (objs[oi].kind != "lib") continue;
            for (uint64_t k = off[a]; k < off[a + 1]; k++) {
                uint32_t b2 = adj[k], oj = atomObj[b2];
                if (oj == oi || adjCut[k]) continue;
                const Obj& tj = objs[oj];
                if (tj.kind != "split" && tj.kind != "lib") continue;
                if (gWeakOnly[b2]) continue;  // inline copy: the referencing binary has its own
                int y = bucket[oj];
                if (allowed(x, y)) continue;
                int nb = tj.kind == "lib" ? SHARED : join(y, x);
                if (tj.kind == "lib") {
                    // Whole lib family moves.
                    for (uint32_t q = 0; q < objs.size(); q++) if (objs[q].family == tj.family) bucket[q] = SHARED;
                } else bucket[oj] = nb;
                if (promoter[oj].first == UINT32_MAX) promoter[oj] = {oi, gName[b2]};
                changed = true;
            }
        }
        fprintf(stderr, "promotion round %d\n", rounds);
    }
    auto bname = [&](int b) -> string {
        if (b < 100) return consumers[b];
        return b == SHARED ? "Shared" : b == LEGACY ? "Legacy" : b == DEAD ? "Dead" : "free";
    };
    {
        ofstream f(out + "/buckets.tsv");
        f << "idx\tfamily\tinitial\tfinal\tlinked_by\tatoms\treached_atoms\tpromoted_by\tpromoted_sym\tpath\n";
        for (uint32_t i = 0; i < objs.size(); i++) {
            auto& o = objs[i];
            string lb;
            for (size_t c = 0; c < NC; c++) if (linked[i] & (1 << c)) { if (!lb.empty()) lb += ","; lb += consumers[c]; }
            size_t ra = 0; for (uint32_t g : objAtoms[i]) if (reach[g]) ra++;
            f << i << "\t" << o.family << "\t" << bname(initial[i]) << "\t" << bname(bucket[i]) << "\t" << lb << "\t"
              << objAtoms[i].size() << "\t" << ra << "\t" << (promoter[i].first == UINT32_MAX ? string("") : to_string(promoter[i].first))
              << "\t" << promoter[i].second << "\t" << o.path << "\n";
        }
    }
    // Cross-binary references from live atoms (binary = family + bucket). Needed exports + weak problems.
    {
        auto binOf = [&](uint32_t oi) { return objs[oi].family + ":" + bname(bucket[oi]); };
        map<tuple<string, string, string>, uint32_t> xr;
        map<tuple<string, string, string>, uint32_t> wx;
        map<tuple<string, string, string>, uint32_t> cx;
        for (uint32_t a = 0; a < NA; a++) {
            if (!reach[a]) continue;
            uint32_t oi = atomObj[a];
            for (uint64_t k = off[a]; k < off[a + 1]; k++) {
                uint32_t b2 = adj[k], oj = atomObj[b2];
                if (oj == oi) continue;
                string bi = binOf(oi), bj = binOf(oj);
                if (adjCut[k] && bi != bj) { cx[{bi, bj, gName[b2]}]++; continue; }
                if (bi == bj) continue;
                const Obj& tj = objs[oj];
                uint32_t la = b2; (void)tj;
                if (gWeakOnly[la]) {
                    // Only a problem if the referencing object doesn't have its own copy (it would then be local).
                    wx[{bi, bj, gName[la]}]++;
                } else xr[{bi, bj, gName[la]}]++;
            }
        }
        ofstream f(out + "/xrefs.tsv");
        for (auto& [k, v] : xr) f << get<0>(k) << "\t" << get<1>(k) << "\t" << get<2>(k) << "\t" << v << "\n";
        ofstream h(out + "/cutxrefs.tsv");
        for (auto& [k, v] : cx) h << get<0>(k) << "\t" << get<1>(k) << "\t" << get<2>(k) << "\t" << v << "\n";
        ofstream g(out + "/weakxrefs.tsv");
        for (auto& [k, v] : wx) g << get<0>(k) << "\t" << get<1>(k) << "\t" << get<2>(k) << "\t" << v << "\n";
    }
    {
        ofstream f(out + "/stats.txt");
        size_t neu = 0; for (auto& o : objs) neu += o.nonExternUnhandled;
        f << "objects " << objs.size() << "\natoms " << NA << "\nedges " << edges.size() << "\nunresolved " << unresolved
          << "\nmissing_roots " << missingRoots << "\nnonextern_unhandled " << neu << "\npromotion_rounds " << rounds << "\n";
    }
    return 0;
}
