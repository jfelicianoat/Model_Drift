param([string]$Carpeta)
Add-Type -AssemblyName System.Drawing
Get-ChildItem -Path $Carpeta -Filter *.bmp | ForEach-Object {
  $destino = [System.IO.Path]::ChangeExtension($_.FullName, '.png')
  $img = [System.Drawing.Image]::FromFile($_.FullName)
  $img.Save($destino, [System.Drawing.Imaging.ImageFormat]::Png)
  $img.Dispose()
  if (Test-Path $destino) { Remove-Item $_.FullName }
}
