(* Use SubTropica's own candidate order and ABI check, including fallback
   to a compatible library when another installation has a stale version. *)
root = Environment["FEYNALL_CHECK_SUBTROPICA"];
PrependTo[$Path, root];
If[Get[FileNameJoin[{root, "Kernel", "init.m"}]] === $Failed, Exit[2]];
info = SubTropica`STVersionInfo[];
If[!AssociationQ[info], Exit[3]];
stringValue[key_] := Replace[Lookup[info, key], Except[_String] -> ""];
result = <|
  "matched" -> TrueQ[info["LibraryVersionMatch"]],
  "required_version" -> stringValue["SubTropicaVersion"],
  "version" -> stringValue["LastProbedLibraryVersion"],
  "path" -> stringValue["HyperFlintLibraryPath"]
|>;
WriteString["stdout", "\nFEYNALL_HF|" <> ExportString[result, "RawJSON", "Compact" -> True] <> "\n"];
