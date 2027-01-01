(* Run only in the doctor's temporary directory. *)
If[CheckAbort[Get[FileNameJoin[{Environment["FEYNALL_BLADE_DIR"], "Blade.wl"}]], $Failed] === $Failed,
  Exit[2]];
If[Blade`Private`$WolframPath === First[$CommandLine],
  Blade`Private`$WolframPath := Sequence[First[$CommandLine], "-noinit"]];
BLNthreads = 1;
BLFamilyDefine[bub1, 4 - 2 eps, {l^2, (l + p)^2}, {l}, {p}, {}, {p^2 -> s}, {1, 1}, {s -> 1}];
actual = BLReduce[{BL[bub1, {2, 1}], BL[bub1, {3, 1}]}];
master = BL[bub1, {1, 1}];
expected = {(-1 + 2 eps) master, (-eps + 2 eps^2) master};
If[!MatchQ[actual, {_, _}] || !FreeQ[actual, $Aborted | $Failed | _BLReduce], Exit[2]];
If[BLFamilyInf[bub1]["Masters"] === {master} && AllTrue[actual - expected, Together[#] === 0 &],
  WriteString["stdout", "\nFEYNALL_BLADE_OK\n"]; Exit[0],
  WriteString["stdout", "\nFEYNALL_BLADE_MISMATCH\n"]; Exit[3]];
