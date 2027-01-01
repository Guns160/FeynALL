(* Use SubTropica's own candidate order and ABI check, including fallback
   to a compatible library when another installation has a stale version. *)
root = Environment["FEYNALL_CHECK_SUBTROPICA"];
PrependTo[$Path, root];
leak = False;
Check[loaded = Get[FileNameJoin[{root, "Kernel", "init.m"}]], leak = True, {General::stnsleak}];
If[loaded === $Failed, Exit[2]];
info = SubTropica`STVersionInfo[];
If[!AssociationQ[info], Exit[3]];
stringValue[key_] := Replace[Lookup[info, key], Except[_String] -> ""];
matched = TrueQ[info["UseLibraryLink"]] && TrueQ[info["LibraryVersionMatch"]];
(* Call the native entry point directly. The CLI and PolynomialQuotient
   fallbacks must not make a broken LibraryLink installation pass. *)
nativeCheck[path_] := Module[{lr, reply, vars = {"x1", "x2", "x3"}},
  lr = LibraryFunctionLoad[path, "hf_find_lr_orders", {"UTF8String"}, "UTF8String"];
  If[Head[lr] =!= LibraryFunction, Return[False]];
  reply = ImportString[lr[ExportString[<|
    "op" -> "find_lr_orders", "xvars" -> vars,
    "polys" -> {"1+x1+x2+x3", "x1*x3+2*x2"}
  |>, "RawJSON"]], "RawJSON"];
  AssociationQ[reply] && reply["nolr"] === False && ListQ[reply["best_order"]] &&
    Sort[reply["best_order"]] === vars
];
(* Partial fractions use an independent FiniteFlow/SPQR backend. *)
spqr = TrueQ[HyperIntica`$UseFFPolynomialQuotient];
checkQuotient[] := Module[{x, qr},
  qr = SubTropica`SPQRPolynomialQuotientRemainder[(x+1)^4, x^2+2, x];
  MatchQ[qr, {_, _}] && Expand[qr[[1]]] === x^2+4 x+4 && Expand[qr[[2]]] === -4 x-7
];
result = <|
  "matched" -> matched,
  "verified" -> (matched && TrueQ[Check[nativeCheck[stringValue["HyperFlintLibraryPath"]], False]]),
  "namespace_leak" -> leak,
  "spqr" -> spqr,
  "spqr_verified" -> (spqr && TrueQ[CheckAbort[Check[checkQuotient[], False], False]]),
  "required_version" -> stringValue["SubTropicaVersion"],
  "version" -> stringValue["LastProbedLibraryVersion"],
  "path" -> stringValue["HyperFlintLibraryPath"]
|>;
WriteString["stdout", "\nFEYNALL_HF|" <> ExportString[result, "RawJSON", "Compact" -> True] <> "\n"];
