(* ::Package:: *)

(* Directory containing Blade.wl and its generated install.m. An explicit
   Blade`$BladePath takes precedence over the worker's environment. *)
If[!ValueQ[Blade`$BladePath],
  Blade`$BladePath = Replace[Environment["FEYNALL_BLADE_DIR"], Except[_String] -> ""]
];
