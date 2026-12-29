(* ::Package:: *)

(* FIRE installation directory, including its bundled LiteRed. *)
If[!ValueQ[$FIREInstallationDirectory],
  $FIREInstallationDirectory = Replace[Environment["FIRE_PATH"], Except[_String] -> ""]
];
If[!ValueQ[$FIREVersion], $FIREVersion = 7];
