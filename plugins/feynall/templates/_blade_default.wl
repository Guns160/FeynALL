SelectFirst[
  Join[
    {FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade"}]},
    Which[
      $SystemID === "MacOSX-ARM64", {
        FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade", "apple-silicon", "blade"}],
        FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade", "apple-silicon"}]
      },
      MemberQ[{"Linux-x86-64", "Linux-ARM64"}, $SystemID] || $OperatingSystem === "Unix", {
        FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade", "linux", "blade"}],
        FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade", "linux"}]
      },
      True, {}
    ]
  ],
  Function[cand, AllTrue[{"Blade.wl", "install.m"}, FileType[FileNameJoin[{cand, #}]] === File &]],
  ""
]
