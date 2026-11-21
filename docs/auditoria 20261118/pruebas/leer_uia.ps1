Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$raiz = [System.Windows.Automation.AutomationElement]::RootElement
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, "Model_Drift 0.4.7")
$win = $raiz.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
if (-not $win) { "ventana no encontrada"; exit 1 }
$todos = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$filas = foreach ($e in $todos) { $c = $e.Current; [pscustomobject]@{ Tipo = $c.ControlType.ProgrammaticName -replace 'ControlType\.',''; Nombre = $c.Name; Clase = $c.ClassName; Foco = $c.IsKeyboardFocusable } }
"Elementos UIA: $($filas.Count)"
$filas | Group-Object Tipo | Sort-Object Count -Descending | ForEach-Object { "{0,-12} {1,4}  con nombre: {2}" -f $_.Name, $_.Count, (@($_.Group | Where-Object { $_.Nombre }).Count) }
""
"Muestra (tipo | nombre | clase):"
$filas | Where-Object { $_.Tipo -in 'Button','Edit','ComboBox','CheckBox','List','Tab','TabItem','Text','Pane' } | Select-Object -First 45 | ForEach-Object { "{0} | {1} | {2}" -f $_.Tipo, $_.Nombre, $_.Clase }
