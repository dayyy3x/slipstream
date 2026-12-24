"""Real overlay, NOT in test mode: automation pressing 'Approve once' without a person must be refused.
Uses UI Automation, so the mouse and keyboard are never touched. Leave the mouse and keyboard alone for ~6 s."""
import subprocess, threading, time
from fakes import NullUI
from skydive.ui.overlay import OverlayUI
ui = OverlayUI(); ui.start(); out = []
threading.Thread(target=lambda: out.append(ui.approve("Practice check", "Nothing will happen.", timeout=8))).start(); time.sleep(1.2)
ps = f'''Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$A=[Windows.Automation.AutomationElement]; $c=New-Object Windows.Automation.PropertyCondition($A::ProcessIdProperty,{ui.info["pid"]})
$n=New-Object Windows.Automation.PropertyCondition($A::NameProperty,"Approve once")
foreach($w in $A::RootElement.FindAll("Children",$c)){{ $b=$w.FindFirst("Descendants",$n); if($b){{ $b.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke(); "invoked" }} }}'''
print(subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip() or "button not found")
time.sleep(.5); print("approved!" if out else "refused, still waiting for a person"); ui.close()
