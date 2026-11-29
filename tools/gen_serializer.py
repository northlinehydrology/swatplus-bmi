"""Generate bmi_state_module.f90: save and load all of SWAT+'s module state.

Rerun for each SWAT+ release (build.sh does); never edit the output by hand.
Reads every module in SWAT+'s src/ and writes, for every module variable
that isn't a parameter or a pointer, Fortran that writes it to an
unformatted stream and reads it back:

- intrinsic scalars and fixed-size arrays: one write;
- allocatable arrays: allocated or not, bounds, then the values;
- derived types: one write and one read routine per type, recursing into
  components the same way.

Each module variable is preceded by a tag naming it, so a file written by
a different build is caught at the first variable that doesn't match.

It also writes a merge, for a warm start with new parameters
(docs/warm-start.md): three states read side by side, the saved one, the
saving run's own start-up and this run's start-up, element by element. An
element the saved run changed after its start-up comes from the saved
state; one it never changed comes from this run's start-up, so parameters
and everything SWAT+ derives from them at start-up are this run's. Counts per
variable and component go to a report. The digest covers the save and load
code only, so the merge leaves the state file's layout and digest as they
were.
Pointers are left out (7 in 62.0.1); SWAT+ points them at a table entry
just before each use, and the save/load test checks that this holds.
Saved locals are left out on the evidence of tests/test_saved_locals.py.

    python tools/gen_serializer.py <SWAT+ src/> <output .f90>
"""

from __future__ import annotations

import hashlib
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from state_inventory import DECL, logical_lines, parse_decl, rank_of  # noqa: E402

SKIP_MODULES = {"bmi_exchange_module", "bmi_state_module", "bmi_reads_module"}


@dataclass
class Item:
    name: str
    base: str            # "real", "type(hyd_output)", "character(len=16)", ...
    rank: int
    allocatable: bool
    pointer: bool
    parameter: bool

    @property
    def tname(self):
        m = re.match(r"type\((\w+)\)", self.base)
        return m.group(1) if m else None


@dataclass
class Module:
    name: str
    file: str
    uses: list = field(default_factory=list)       # (module, set of names or None)
    types: dict = field(default_factory=dict)      # type name -> [Item]
    vars: list = field(default_factory=list)


def parse(src: Path) -> dict[str, Module]:
    mods: dict[str, Module] = {}
    for path in sorted(src.glob("*.f90")):
        mod = None
        in_type = None
        type_contains = False
        interface = 0
        for stmt in logical_lines(path.read_text(errors="replace")):
            low = stmt.strip().lower()
            if re.match(r"(abstract\s+)?interface\b", low):
                interface += 1
                continue
            if re.match(r"end\s*interface\b", low):
                interface -= 1
                continue
            if interface:
                continue
            m = re.match(r"module\s+(\w+)\s*$", low)
            if m and not low.startswith("module procedure"):
                mod = Module(m.group(1), path.name)
                mods[mod.name] = mod
                continue
            if mod is None:
                continue
            if re.match(r"end\s*module\b", low):
                mod = None
                continue
            if low.startswith("contains") and in_type is None:
                mod = None          # module procedures follow: no more module state
                continue
            m = re.match(r"use\s*(?:,\s*\w+\s*::)?\s*(\w+)\s*(?:,\s*only\s*:\s*(.*))?$", low)
            if m and in_type is None:
                only = None
                if m.group(2) is not None:
                    only = {x.split("=>")[-1].strip() for x in m.group(2).split(",") if x.strip()}
                mod.uses.append((m.group(1), only))
                continue
            m = re.match(r"type\s*(?:,\s*[\w(), ]+)?(?:::)?\s*(\w+)\s*$", low)
            if m and not low.startswith("type(") and not low.startswith("type ("):
                in_type = m.group(1)
                type_contains = False
                mod.types[in_type] = []
                continue
            if in_type is not None:
                if re.match(r"end\s*type\b", low):
                    in_type = None
                elif low.startswith("contains"):
                    type_contains = True
                elif not type_contains and DECL.match(stmt):
                    mod.types[in_type].extend(items(stmt))
                continue
            if DECL.match(stmt) and not re.search(r"\bfunction\b", low):
                mod.vars.extend(items(stmt))
    return mods


def items(stmt):
    parsed = parse_decl(stmt)
    if parsed is None:
        raise ValueError(f"can't read: {stmt.strip()[:120]}")
    base, attrs, names = parsed
    return [Item(n, base, rank_of(dims, attrs), "allocatable" in attrs, "pointer" in attrs,
                 "parameter" in attrs) for n, dims, _ in names]


class Gen:
    def __init__(self, mods):
        self.mods = mods
        self.type_ids: dict[tuple[str, str], str] = {}
        for mname in sorted(mods):
            for tname in mods[mname].types:
                self.type_ids[(mname, tname)] = f"t{len(self.type_ids) + 1}"

    def resolve(self, mname, tname, seen=None):
        """The (module, type) a type name means inside module mname."""
        seen = seen or set()
        if mname in seen or mname not in self.mods:
            return None
        seen.add(mname)
        m = self.mods[mname]
        if tname in m.types:
            return (mname, tname)
        for used, only in m.uses:
            if only is not None and tname not in only:
                continue
            r = self.resolve(used, tname, seen)
            if r:
                return r
        return None

    def tid(self, mname, tname):
        r = self.resolve(mname, tname)
        if r is None:
            raise ValueError(f"type {tname} used in {mname} not found")
        return self.type_ids[r]

    # -- code for one item (a module variable or a component) ------------

    def save(self, ref, it, owner, ind):
        if it.allocatable and it.rank == 0:          # allocatable scalar, often character(len=:)
            body = ([f"{ind}  write (u) len({ref})"] if it.base.startswith("character") else [])
            body += ([f"{ind}  write (u) {ref}"] if it.tname is None
                     else [f"{ind}  call swx_w_{self.tid(owner, it.tname)} (u, {ref})"])
            return [f"{ind}write (u) allocated({ref})", f"{ind}if (allocated({ref})) then", *body,
                    f"{ind}end if"]
        if it.tname is None:
            if not it.allocatable:
                return [f"{ind}write (u) {ref}"]
            return [f"{ind}write (u) allocated({ref})",
                    f"{ind}if (allocated({ref})) then",
                    f"{ind}  write (u) lbound({ref}), ubound({ref})",
                    f"{ind}  write (u) {ref}",
                    f"{ind}end if"]
        t = self.tid(owner, it.tname)
        if it.rank == 0:
            return [f"{ind}call swx_w_{t} (u, {ref})"]
        loops = self.loops(ref, it.rank, ind + ("  " if it.allocatable else ""),
                           f"call swx_w_{t} (u, {ref}({self.idx(it.rank)}))")
        if not it.allocatable:
            return loops
        return [f"{ind}write (u) allocated({ref})",
                f"{ind}if (allocated({ref})) then",
                f"{ind}  write (u) lbound({ref}), ubound({ref})", *loops,
                f"{ind}end if"]

    def load(self, ref, it, owner, ind):
        r = it.rank
        if it.allocatable and r == 0:
            if it.base.startswith("character"):
                alloc = [f"{ind}  read (u) lb(1)", f"{ind}  allocate (character(len=lb(1)) :: {ref})"]
            else:
                alloc = [f"{ind}  allocate ({ref})"]
            body = ([f"{ind}  read (u) {ref}"] if it.tname is None
                    else [f"{ind}  call swx_r_{self.tid(owner, it.tname)} (u, {ref})"])
            return [f"{ind}read (u) al", f"{ind}if (allocated({ref})) deallocate ({ref})",
                    f"{ind}if (al) then", *alloc, *body, f"{ind}end if"]
        bounds = ", ".join(f"lb({k}):ub({k})" for k in range(1, r + 1))
        if it.tname is None:
            if not it.allocatable:
                return [f"{ind}read (u) {ref}"]
            return [f"{ind}read (u) al",
                    f"{ind}if (allocated({ref})) deallocate ({ref})",
                    f"{ind}if (al) then",
                    f"{ind}  read (u) lb(1:{r}), ub(1:{r})",
                    f"{ind}  allocate ({ref}({bounds}))",
                    f"{ind}  read (u) {ref}",
                    f"{ind}end if"]
        t = self.tid(owner, it.tname)
        if r == 0:
            return [f"{ind}call swx_r_{t} (u, {ref})"]
        loops = self.loops(ref, r, ind + ("  " if it.allocatable else ""),
                           f"call swx_r_{t} (u, {ref}({self.idx(r)}))")
        if not it.allocatable:
            return loops
        return [f"{ind}read (u) al",
                f"{ind}if (allocated({ref})) deallocate ({ref})",
                f"{ind}if (al) then",
                f"{ind}  read (u) lb(1:{r}), ub(1:{r})",
                f"{ind}  allocate ({ref}({bounds}))", *loops,
                f"{ind}end if"]


    # -- the merge, for a warm start with new parameters -----------------

    def cid(self, name):
        if name not in self.cids:
            self.cids[name] = len(self.cids) + 1
        return self.cids[name]

    def merge(self, ref, it, owner, ind, name):
        """Fortran that reads one item from the saved state (us), the saving run's start-up (ub)
        and this run's start-up (un). Where all three have the same shape, element by element:
        the saved value where it differs from the saving run's start-up, else this run's. An
        allocatable whose shape differs: this run's whole where the saved state's is still its
        start-up's (the shape comes from this run's inputs), else the saved state's whole (the
        run allocated it)."""
        c = self.cid(name)
        r = it.rank
        derived = it.tname is not None
        t = self.tid(owner, it.tname) if derived else None
        es = f"int(storage_size({ref})/8, 8)"
        if not it.allocatable:
            if derived and r == 0:
                return [f"{ind}call swx_g_{t} (us, ub, un, {ref})"]
            if derived:
                return self.loops(ref, r, ind, f"call swx_g_{t} (us, ub, un, {ref}({self.idx(r)}))")
            if r == 0:
                return [f"{ind}call swx_mix (us, ub, un, {es}, {es}, {c})",
                        f"{ind}{ref} = transfer (swx_buf(1:swx_nb), {ref})"]
            return [f"{ind}call swx_mix (us, ub, un, {es} * size({ref}, kind=8), {es}, {c})",
                    f"{ind}{ref} = reshape (transfer (swx_buf(1:swx_nb), {ref}, size({ref})), shape({ref}))"]

        chars = not derived and r == 0 and it.base.startswith("character")
        out = [f"{ind}read (us) als", f"{ind}read (ub) alb", f"{ind}read (un) aln",
               f"{ind}lbs = 0; ubs = 0; lbb = 0; ubb = 0; lbn = 0; ubn = 0"]
        if r > 0:
            out += [f"{ind}if (als) read (us) lbs(1:{r}), ubs(1:{r})",
                    f"{ind}if (alb) read (ub) lbb(1:{r}), ubb(1:{r})",
                    f"{ind}if (aln) read (un) lbn(1:{r}), ubn(1:{r})"]
        elif chars:                                   # a deferred-length string: its length, as ubs(1)
            out += [f"{ind}if (als) read (us) ubs(1)", f"{ind}if (alb) read (ub) ubb(1)",
                    f"{ind}if (aln) read (un) ubn(1)"]
        out += [f"{ind}sb = (als .eqv. alb) .and. all(lbs == lbb) .and. all(ubs == ubb)",
                f"{ind}bn = (alb .eqv. aln) .and. all(lbb == lbn) .and. all(ubb == ubn)",
                f"{ind}if (allocated({ref})) deallocate ({ref})"]

        def alloc(l, u):
            if chars:
                return [f"{ind}    allocate (character(len={u}(1)) :: {ref})"]
            if r == 0:
                return [f"{ind}    allocate ({ref})"]
            return [f"{ind}    allocate ({ref}(" + ", ".join(f"{l}({k}):{u}({k})" for k in range(1, r + 1)) + "))"]

        def nbytes(l, u):                       # of an intrinsic item with those bounds
            if chars:
                return f"int({u}(1), 8)"
            if r == 0:
                return es
            return f"{es} * product(max(0_8, int({u}(1:{r}) - {l}(1:{r}) + 1, 8)))"

        def take(us, l, u):                     # read the whole item from unit us into ref
            if not derived:
                return [*alloc(l, u), f"{ind}    read ({us}) {ref}"]
            if r == 0:
                return [*alloc(l, u), f"{ind}    call swx_r_{t} ({us}, {ref})"]
            return [*alloc(l, u), *self.loops(ref, r, ind + "    ", f"call swx_r_{t} ({us}, {ref}({self.idx(r)}))")]

        def skip(u_, flag, l, u):
            if not derived:
                return [f"{ind}  if ({flag}) call swx_skip ({u_}, {nbytes(l, u)})"]
            if r == 0:
                return [f"{ind}  if ({flag}) call swx_k_{t} ({u_})"]
            return [f"{ind}  if ({flag}) then",
                    f"{ind}    do k8 = 1, product(max(0_8, int({u}(1:{r}) - {l}(1:{r}) + 1, 8)))",
                    f"{ind}      call swx_k_{t} ({u_})",
                    f"{ind}    end do",
                    f"{ind}  end if"]

        # all three the same shape and allocated: element by element
        same = [*alloc("lbs", "ubs")]
        if derived:
            same += ([f"{ind}    call swx_g_{t} (us, ub, un, {ref})"] if r == 0 else
                     self.loops(ref, r, ind + "    ", f"call swx_g_{t} (us, ub, un, {ref}({self.idx(r)}))"))
        elif chars:
            same += [f"{ind}    call swx_mix (us, ub, un, int(ubs(1), 8), int(ubs(1), 8), {c})",
                     f"{ind}    if (ubs(1) > 0) {ref} = transfer (swx_buf(1:swx_nb), {ref})"]
        elif r == 0:
            same += [f"{ind}    call swx_mix (us, ub, un, {es}, {es}, {c})",
                     f"{ind}    {ref} = transfer (swx_buf(1:swx_nb), {ref})"]
        else:
            same += [f"{ind}    call swx_mix (us, ub, un, {es} * size({ref}, kind=8), {es}, {c})",
                     f"{ind}    {ref} = reshape (transfer (swx_buf(1:swx_nb), {ref}, size({ref})), shape({ref}))"]
        out += [f"{ind}if (sb .and. bn) then",
                f"{ind}  if (als) then", *same, f"{ind}  end if",
                f"{ind}else if (sb) then",              # the shape follows this run's inputs
                f"{ind}  call swx_reshaped ({c}, 6)",
                f"{ind}  if (aln) then", *take("un", "lbn", "ubn"), f"{ind}  end if",
                *skip("us", "als", "lbs", "ubs"), *skip("ub", "alb", "lbb", "ubb"),
                f"{ind}else",                           # the saved run allocated it
                f"{ind}  call swx_reshaped ({c}, 5)",
                f"{ind}  if (als) then", *take("us", "lbs", "ubs"), f"{ind}  end if",
                *skip("ub", "alb", "lbb", "ubb"), *skip("un", "aln", "lbn", "ubn"),
                f"{ind}end if"]
        return out

    MERGE_DECL = ["      integer, intent(in) :: us, ub, un",
                  "      integer :: i1, i2, i3",
                  "      integer(8) :: k8",
                  "      integer :: lbs(3), ubs(3), lbb(3), ubb(3), lbn(3), ubn(3)",
                  "      logical :: als, alb, aln, sb, bn"]
    MERGE_INIT = ("      i1 = 0; i2 = 0; i3 = 0; k8 = 0; lbs = 0; ubs = 0; lbb = 0; ubb = 0; lbn = 0; ubn = 0; "
                  "als = .false.; alb = .false.; aln = .false.; sb = .false.; bn = .false.")

    def module_merge(self, mname):
        m = self.mods[mname]
        vs = [v for v in m.vars if not v.parameter and not v.pointer]
        if not vs:
            return []
        uses = [f"      use {mname}, only : v{k} => {v.name}" for k, v in enumerate(vs, 1)]
        out = [f"      subroutine swx_merge_m{self.n_mod[mname]} (us, ub, un)", *uses, *self.MERGE_DECL,
               "      character(len=80) :: tag", self.MERGE_INIT]
        for k, v in enumerate(vs, 1):
            tag = f"{mname}::{v.name}"
            for u in ("us", "ub", "un"):
                out += [f"      read ({u}) tag", f"      if (tag /= \"{tag}\") call swx_mismatch (tag, \"{tag}\")"]
            out += self.merge(f"v{k}", v, mname, "      ", tag)
        return out + ["      end subroutine", ""]

    def type_merge(self, mname, tname):
        t = self.type_ids[(mname, tname)]
        comps = [c for c in self.mods[mname].types[tname] if not c.pointer and not c.parameter]
        g = [f"      recursive subroutine swx_g_{t} (us, ub, un, x)", f"      use {mname}, only : {t} => {tname}",
             *self.MERGE_DECL, f"      type ({t}), intent(inout) :: x", self.MERGE_INIT]
        for c in comps:
            g += self.merge(f"x%{c.name}", c, mname, "      ", f"{mname}::{tname}%{c.name}")
        k = [f"      recursive subroutine swx_k_{t} (u)", f"      use {mname}, only : {t} => {tname}",
             "      integer, intent(in) :: u", f"      type ({t}), allocatable :: x",
             "      allocate (x)", f"      call swx_r_{t} (u, x)", "      deallocate (x)"]
        return g + ["      end subroutine", ""] + k + ["      end subroutine", ""]

    def merge_support(self):
        n = len(self.cids)
        names = [f'      swx_name({k}) = "{name}"' for name, k in self.cids.items()]
        return f'''
!!    -- the merge, for a warm start with new parameters ----------------

      subroutine swx_mix (us, ub, un, nb, es, c)

!!    reads nb bytes, elements of es bytes, from each stream; swx_buf gets,
!!    element by element, the saved one where it differs from the saved
!!    run's start-up, else this run's start-up. Counts go to swx_cnt(:, c):
!!    1 elements, 2 from the saved state, 3 from this run's start-up where it
!!    differs from the saved run's (a parameter or what SWAT+ derives from
!!    one), 4 from the saved state where the two start-ups differ (a state
!!    that starts from a parameter, or a parameter SWAT+ changed after its
!!    start-up); and, for an allocatable whose shape differs (swx_reshaped),
!!    5 taken whole from the saved state, 6 whole from this run's start-up

      integer, intent(in) :: us, ub, un, c
      integer(8), intent(in) :: nb, es
      integer(8) :: k, lo, hi
      logical :: own

      if (.not. allocated(swx_buf)) allocate (swx_buf(max(nb, 1024_8)), swx_bb(max(nb, 1024_8)),  &
                                              swx_nn(max(nb, 1024_8)))
      if (size(swx_buf, kind=8) < nb) then
        deallocate (swx_buf, swx_bb, swx_nn)
        allocate (swx_buf(2 * nb), swx_bb(2 * nb), swx_nn(2 * nb))
      end if
      swx_nb = nb
      if (nb == 0) return
      read (us) swx_buf(1:nb)
      read (ub) swx_bb(1:nb)
      read (un) swx_nn(1:nb)
      do k = 0, nb / es - 1
        lo = k * es + 1
        hi = lo + es - 1
        own = any(swx_nn(lo:hi) /= swx_bb(lo:hi))
        swx_cnt(1, c) = swx_cnt(1, c) + 1
        if (all(swx_buf(lo:hi) == swx_bb(lo:hi))) then
          if (own) then
            swx_buf(lo:hi) = swx_nn(lo:hi)
            swx_cnt(3, c) = swx_cnt(3, c) + 1
          end if
        else
          swx_cnt(2, c) = swx_cnt(2, c) + 1
          if (own) swx_cnt(4, c) = swx_cnt(4, c) + 1
        end if
      end do
      return
      end subroutine swx_mix

      subroutine swx_skip (u, nb)
      integer, intent(in) :: u
      integer(8), intent(in) :: nb
      integer(8) :: p
      if (nb <= 0) return
      inquire (unit=u, pos=p)
      read (u, pos=p + nb)
      return
      end subroutine swx_skip

      subroutine swx_reshaped (c, k)
      integer, intent(in) :: c, k
      swx_cnt(k, c) = swx_cnt(k, c) + 1
      return
      end subroutine swx_reshaped

      subroutine swx_state_merge (us, ub, un)

!!    us the saved state, ub the saving run's start-up, un this run's
!!    start-up, each at its first module variable

      integer, intent(in) :: us, ub, un
      if (allocated(swx_cnt)) deallocate (swx_cnt)
      allocate (swx_cnt(6, {n}))
      swx_cnt = 0
{chr(10).join(self.merge_calls)}
      return
      end subroutine swx_state_merge

      subroutine swx_merge_report (path)

!!    the counts of the last merge, one line per variable or component that
!!    has any: name, elements, from saved, from own start-up, saved where the
!!    start-ups differ, and allocatables of another shape taken whole from the
!!    saved state or from this run's start-up

      character(len=*), intent(in) :: path
      character(len=96), allocatable :: swx_name(:)
      integer :: u, k
      allocate (swx_name({n}))
{chr(10).join(names)}
      open (newunit=u, file=path, status="replace", action="write")
      write (u, "(a)") "name,elements,saved,own,saved_over_own,shape_saved,shape_own"
      do k = 1, {n}
        if (all(swx_cnt(:, k) == 0)) cycle
        write (u, "(a,6(',',i0))") trim(swx_name(k)), swx_cnt(:, k)
      end do
      close (u)
      return
      end subroutine swx_merge_report
'''

    @staticmethod
    def idx(r):
        return ", ".join(f"i{k}" for k in range(1, r + 1))

    @staticmethod
    def loops(ref, r, ind, body):
        out = []
        for k in range(r, 0, -1):            # last index outermost: column-major order
            out.append(f"{ind}{'  ' * (r - k)}do i{k} = lbound({ref},{k}), ubound({ref},{k})")
        out.append(f"{ind}{'  ' * r}{body}")
        for k in range(1, r + 1):
            out.append(f"{ind}{'  ' * (r - k)}end do")
        return out

    # -- whole file -----------------------------------------------------

    def module_routines(self, mname):
        m = self.mods[mname]
        vs = [v for v in m.vars if not v.parameter and not v.pointer]
        if not vs:
            return [], []
        uses = [f"      use {mname}, only : v{k} => {v.name}" for k, v in enumerate(vs, 1)]
        decl = ["      integer, intent(in) :: u",
                "      integer :: i1, i2, i3",
                "      integer :: lb(3), ub(3)",
                "      logical :: al",
                "      character(len=80) :: tag"]
        sv, ld = [], []
        for k, v in enumerate(vs, 1):
            tag = f"{mname}::{v.name}"
            sv += [f"      tag = \"{tag}\"", "      write (u) tag", *self.save(f"v{k}", v, mname, "      ")]
            ld += ["      read (u) tag", f"      if (tag /= \"{tag}\") call swx_mismatch (tag, \"{tag}\")",
                   *self.load(f"v{k}", v, mname, "      ")]
        n = self.n_mod[mname]
        s = [f"!!    {mname} ({m.file}): {len(vs)} variables",
             f"      subroutine swx_save_m{n} (u)", *uses, *decl, "      i1 = 0; i2 = 0; i3 = 0; lb = 0; ub = 0; al = .false.",
             *sv, "      end subroutine", ""]
        l = [f"      subroutine swx_load_m{n} (u)", *uses, *decl, "      i1 = 0; i2 = 0; i3 = 0; lb = 0; ub = 0; al = .false.",
             *ld, "      end subroutine", ""]
        return s, l

    def type_routines(self, mname, tname):
        t = self.type_ids[(mname, tname)]
        comps = [c for c in self.mods[mname].types[tname] if not c.pointer and not c.parameter]
        head = [f"      use {mname}, only : {t} => {tname}",
                "      integer, intent(in) :: u",
                "      integer :: i1, i2, i3",
                "      integer :: lb(3), ub(3)",
                "      logical :: al"]
        init = "      i1 = 0; i2 = 0; i3 = 0; lb = 0; ub = 0; al = .false."
        w = [f"!!    {mname}::{tname}", f"      recursive subroutine swx_w_{t} (u, x)", *head,
             f"      type ({t}), intent(in) :: x", init]
        r = [f"      recursive subroutine swx_r_{t} (u, x)", *head, f"      type ({t}), intent(inout) :: x", init]
        for c in comps:
            w += self.save(f"x%{c.name}", c, mname, "      ")
            r += self.load(f"x%{c.name}", c, mname, "      ")
        return w + ["      end subroutine", ""] + r + ["      end subroutine", ""]

    def generate(self, release_note):
        names = [m for m in sorted(self.mods) if m not in SKIP_MODULES]
        self.n_mod = {m: k for k, m in enumerate(names, 1)}
        body, saves, loads = [], [], []
        for m in names:
            s, l = self.module_routines(m)
            if s:
                body += s + l
                saves.append(f"      call swx_save_m{self.n_mod[m]} (u)")
                loads.append(f"      call swx_load_m{self.n_mod[m]} (u)")
        for (m, tname) in self.type_ids:
            if m in SKIP_MODULES:
                continue
            body += self.type_routines(m, tname)
        text = "\n".join(body)
        digest = hashlib.sha256(text.encode()).hexdigest()[:16]
        self.cids = {}
        merge = []
        self.merge_calls = []
        for m in names:
            mm = self.module_merge(m)
            if mm:
                merge += mm
                self.merge_calls.append(f"      call swx_merge_m{self.n_mod[m]} (us, ub, un)")
        for (m, tname) in self.type_ids:
            if m in SKIP_MODULES:
                continue
            merge += self.type_merge(m, tname)
        text = text + "\n" + "\n".join(merge) + self.merge_support()
        head = f'''      module bmi_state_module

!!    GENERATED by tools/gen_serializer.py from {release_note}. Do not edit;
!!    rerun the generator for each SWAT+ release.
!!
!!    Saves and loads every SWAT+ module variable except parameters and
!!    pointers, as unformatted stream, for the exchange mode's save and
!!    load commands; and merges a saved state with this run's start-up, for
!!    a warm start with new parameters (docs/warm-start.md).

      implicit none

      private
      public :: swx_state_save, swx_state_load, swx_state_digest, swx_state_merge, swx_merge_report

      character(len=16), parameter :: swx_state_digest = "{digest}"

      !! the merge's work buffers and counts (swx_mix)
      integer(1), allocatable :: swx_buf(:), swx_bb(:), swx_nn(:)
      integer(8) :: swx_nb = 0
      integer(8), allocatable :: swx_cnt(:,:)

      contains

      subroutine swx_state_save (u)
      integer, intent(in) :: u
{chr(10).join(saves)}
      end subroutine swx_state_save

      subroutine swx_state_load (u)
      integer, intent(in) :: u
{chr(10).join(loads)}
      end subroutine swx_state_load

      subroutine swx_mismatch (got, want)
      character(len=*), intent(in) :: got, want
      write (*,*) "state file does not match this build: found ", trim(got), ", expected ", trim(want)
      error stop 5
      end subroutine swx_mismatch

'''
        return head + text + "\n      end module bmi_state_module\n", len(saves), len(self.type_ids)


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    mods = parse(src)
    g = Gen(mods)
    text, nmod, ntype = g.generate(f"SWAT+ {src.resolve().parent.name}/src")
    out.write_text(text)
    nvar = sum(len([v for v in m.vars if not v.parameter and not v.pointer])
               for k, m in mods.items() if k not in SKIP_MODULES)
    print(f"wrote {out}: {nmod} modules, {nvar} variables, {ntype} types, {len(text.splitlines())} lines")


if __name__ == "__main__":
    main()
