param([string]$Pptx, [string]$OutDir)
# Exports a deck to PDF and one PNG per slide using the installed Microsoft PowerPoint.
$ErrorActionPreference = "Stop"
$pp = New-Object -ComObject PowerPoint.Application
try {
  $pres = $pp.Presentations.Open($Pptx, $true, $false, $false)  # read-only, no title, no window
  $pdf = [IO.Path]::ChangeExtension($Pptx, ".pdf")
  $pres.SaveAs($pdf, 32)  # ppSaveAsPDF
  New-Item -ItemType Directory -Force $OutDir | Out-Null
  Get-ChildItem $OutDir -Filter "slide-*.png" | Remove-Item
  for ($i = 1; $i -le $pres.Slides.Count; $i++) {
    $pres.Slides.Item($i).Export((Join-Path $OutDir ("slide-{0:D2}.png" -f $i)), "PNG", 1600, 900)
  }
  "slides: $($pres.Slides.Count)  pdf: $pdf"
  $pres.Close()
} finally {
  $pp.Quit()
  [void][Runtime.InteropServices.Marshal]::ReleaseComObject($pp)
}
