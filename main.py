import os
import psutil
import platform
import datetime
import plotly.graph_objects as go
import pandas as pd
import subprocess
import winreg
import csv
import sys
# import the service scanner (English filename)
from scan_services import get_services

# Basic config
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "outputs")
os.makedirs(OUTPUT_DIR, exist_ok=True)
TIMESTAMP = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

# function to save CSV
def save_csv(name, header, rows):
    """Save rows to CSV file under the outputs directory."""
    path = os.path.join(OUTPUT_DIR, name)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    print(f"[OK] {name} saved ({len(rows)} rows)")

# collecting system info
print("1/6 - Collecting system info...")
system_info = {
    "System": f"{platform.system()} {platform.release()}",
    "Version": platform.version(),
    "Processor": platform.processor(),
    "Architecture": platform.architecture()[0],
    "Host": platform.node()
}

# save system info to txt
with open(os.path.join(OUTPUT_DIR, f"system_{TIMESTAMP}.txt"), "w", encoding="utf-8") as f:
    for k, v in system_info.items():
        f.write(f"{k}: {v}\n")

# scanning processes
print("2/6 - Scanning processes...")
proc_rows = []
for p in psutil.process_iter(['pid', 'name', 'username', 'cpu_percent', 'memory_percent']):
    try:
        info = p.info
        proc_rows.append([
            info.get('pid'),
            info.get('name'),
            info.get('username'),
            info.get('cpu_percent'),
            info.get('memory_percent')
        ])
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        continue
save_csv(f"processes_{TIMESTAMP}.csv", ["PID", "Name", "User", "CPU%", "Mem%"], proc_rows)

# collecting drive info
print("3/6 - Collecting drive info...")
drives_info = []
for part in psutil.disk_partitions(all=False):
    try:
        uso = psutil.disk_usage(part.mountpoint)
        drives_info.append([
            part.device,
            round(uso.total / (1024 ** 3), 2),
            round(uso.used / (1024 ** 3), 2),
            round(uso.free / (1024 ** 3), 2),
            part.mountpoint
        ])
    except PermissionError:
        continue
save_csv(f"drives_{TIMESTAMP}.csv", ["Device", "Total(GB)", "Used(GB)", "Free(GB)", "Mountpoint"], drives_info)
df_drives = pd.DataFrame(drives_info, columns=["Drive", "Total (GB)", "Used (GB)", "Free (GB)", "Mountpoint"])

# collecting running services
print("4/6 - Collecting services (using helper)...")

# Use local utility scan_servicos.py (PowerShell + heuristic) to collect non-Windows services
try:
    non_windows_services = get_services()
except Exception as e:
    print(f"Error calling get_services(): {e}")
    non_windows_services = []

print(f"  non-windows services found: {len(non_windows_services)}")

# prepare rows for CSV
if not non_windows_services:
    serv_rows = [["(no non-windows service found)", "", "", ""]]
else:
    serv_rows = [[
        s.get('name', ''),
        s.get('display_name', ''),
        s.get('binpath', ''),
        s.get('state', '')
    ] for s in non_windows_services]

# save csv
save_csv(f"non_windows_services_{TIMESTAMP}.csv",
         ["Service Name", "Display Name", "Executable Path", "State"],
         serv_rows)

# collecting installed programs
print("5/6 - Collecting installed programs...")
def list_installed_programs():
    registry_paths = [
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
    ]
    output = []
    for path in registry_paths:
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path)
            for i in range(0, winreg.QueryInfoKey(key)[0]):
                sub = winreg.EnumKey(key, i)
                subkey = winreg.OpenKey(key, sub)
                try:
                    name = winreg.QueryValueEx(subkey, "DisplayName")[0]
                    ver = ""
                    try:
                        ver = winreg.QueryValueEx(subkey, "DisplayVersion")[0]
                    except Exception:
                        pass
                    output.append([name, ver])
                except Exception:
                    pass
        except FileNotFoundError:
            pass
    return output

installed_programs = list_installed_programs()
save_csv(f"installed_programs_{TIMESTAMP}.csv", ["Name", "Version"], installed_programs)

# scanning files - allow drive selection
print("6/6 - Scanning files (this may take a long time)...")
exclude = ["$Recycle.Bin", "Windows", "Program Files", "Program Files (x86)", "ProgramData", "AppData", "System Volume Information", "Recycler"]
files_list = []

# list all available drives
all_drives = []
for part in psutil.disk_partitions(all=False):
    if os.path.exists(part.mountpoint):
        all_drives.append(part.mountpoint)

# show available drives and allow selection
print("\nAvailable drives:")
for i, drive in enumerate(all_drives, 1):
    print(f"{i}. {drive}")

ignore = input("\nIgnore any drive? (enter numbers separated by comma or ENTER to scan all): ").strip()
if ignore:
    try:
        ignore_indices = [int(x.strip()) - 1 for x in ignore.split(',')]
        selected_drives = [d for i, d in enumerate(all_drives) if i not in ignore_indices]
    except ValueError:
        print("Invalid input, will scan all drives.")
        selected_drives = all_drives
else:
    selected_drives = all_drives

print(f"\nWill scan these drives: {', '.join(selected_drives)}")

for mount in selected_drives:
    print(f"  - Scanning {mount} ...")
    for root, dirs, files in os.walk(mount):
        # skip common system folders
        if any(ex.lower() in root.lower() for ex in exclude):
            continue
        for name in files:
            path = os.path.join(root, name)
            try:
                size = os.path.getsize(path)
                modified = datetime.datetime.fromtimestamp(os.path.getmtime(path)).isoformat(sep=' ', timespec='seconds')
                files_list.append([path, round(size / (1024**2), 2), modified])
            except (PermissionError, FileNotFoundError):
                continue

save_csv(f"files_{TIMESTAMP}.csv", ["Path", "Size(MB)", "LastModified"], files_list)

print("\nScan complete! Generating HTML...")

# create dataframes
df_proc = pd.DataFrame(proc_rows, columns=["PID", "Name", "User", "CPU%", "Mem%"]).sort_values("CPU%", ascending=False)
df_files = pd.DataFrame(files_list, columns=["Path", "Size (MB)", "Last Modified"])
df_serv = pd.DataFrame(serv_rows, columns=["Service Name", "Display Name", "Executable Path", "State"])
df_prog = pd.DataFrame(installed_programs, columns=["Name", "Version"])
df_drives = pd.DataFrame(drives_info, columns=["Drive", "Total (GB)", "Used (GB)", "Free (GB)", "Mountpoint"])

# drives chart
fig_drives = go.Figure(data=[
    go.Bar(name='Used (GB)', x=df_drives['Drive'], y=df_drives['Used (GB)']),
    go.Bar(name='Free (GB)', x=df_drives['Drive'], y=df_drives['Free (GB)'])
])
fig_drives.update_layout(barmode='stack', title='Disk Space by Drive')

# build the html
html = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>System Report</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdn.datatables.net/1.13.6/css/dataTables.bootstrap5.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <script src="https://code.jquery.com/jquery-3.7.0.js"></script>
    <script src="https://cdn.datatables.net/1.13.6/js/jquery.dataTables.min.js"></script>
    <script src="https://cdn.datatables.net/1.13.6/js/dataTables.bootstrap5.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
    $(document).ready(function() {{
        /* Initialize DataTables by ID and store instances */
    var tableIds = ['table_serv', 'table_proc', 'table_prog', 'table_files'];
        window._dt_instances = {{}};

        /* Collapse handler to toggle chevron icons */
        document.querySelectorAll('.collapse').forEach(function(el) {{
            el.addEventListener('show.bs.collapse', function() {{
                this.previousElementSibling.querySelector('.fa-chevron-down')
                    .classList.replace('fa-chevron-down', 'fa-chevron-up');
            }});
            el.addEventListener('hide.bs.collapse', function() {{
                this.previousElementSibling.querySelector('.fa-chevron-up')
                    .classList.replace('fa-chevron-up', 'fa-chevron-down');
            }});
        }});

        tableIds.forEach(function(tid) {{
            var el = document.getElementById(tid);
            if (el) {{
                window._dt_instances[tid] = $(el).DataTable({{
                    'pageLength': 25,
                    'order': []
                }});
            }}
        }});

        /* Section search */
        $('.table-search').on('keyup', function() {{
            var tid = $(this).data('target');
            var q = $(this).val();
            if (window._dt_instances && window._dt_instances[tid]) {{
                window._dt_instances[tid].search(q).draw();
            }}
        }});

        /* Global search: applies to all tables */
        $('#global_search').on('keyup', function() {{
            var q = $(this).val();
            for (var k in window._dt_instances) {{
                window._dt_instances[k].search(q).draw();
            }}
        }});
    }});
    </script>
    <style>
        body {{ background-color: #f8f9fa; }}
        .content {{ margin: 30px; }}
        .card {{ margin-bottom: 20px; box-shadow: 0 0.125rem 0.25rem rgba(0,0,0,0.075); }}
        .card-header {{ background-color: #f8f9fa; }}
        .card-header .fas {{ transition: transform 0.3s ease; }}
        .card-header[aria-expanded="true"] .fas {{ transform: rotate(180deg); }}
        .metric-card {{ text-align: center; padding: 20px; }}
        .metric-icon {{ font-size: 2em; margin-bottom: 10px; }}
        .metric-value {{ font-size: 1.5em; font-weight: bold; }}
        .metric-label {{ color: #6c757d; }}
        .system-info {{ background-color: white; padding: 20px; border-radius: 5px; margin-bottom: 20px; }}
    </style>
</head>
<body>
<div class="content">
    <div class="container-fluid">
    <h1 class="mb-4">System Report — {TIMESTAMP}</h1>

        <!-- Barra de busca global -->
        <div class="card mb-4">
            <div class="card-body">
                <div class="input-group">
                    <span class="input-group-text"><i class="fas fa-search"></i></span>
                    <input type="text" class="form-control" id="global_search" placeholder="Global search - type to filter across all tables...">
                </div>
            </div>
        </div>
        
        <!-- Cards de Métricas -->
        <div class="card mb-4">
            <div class="card-header" data-bs-toggle="collapse" data-bs-target="#metricas-body" style="cursor: pointer;">
                <div class="d-flex justify-content-between align-items-center">
                    <h5 class="mb-0"><i class="fas fa-tachometer-alt me-2"></i>System Metrics</h5>
                    <i class="fas fa-chevron-down"></i>
                </div>
            </div>
            <div class="collapse" id="metricas-body">
                <div class="card-body">
                    <div class="row">
                        <div class="col-md-4">
                            <div class="metric-card">
                                <div class="metric-icon text-primary">
                                    <i class="fas fa-microchip"></i>
                                </div>
                                <div class="metric-value">{psutil.cpu_percent(interval=0.2)}%</div>
                                <div class="metric-label">CPU Usage</div>
                            </div>
                        </div>
                        <div class="col-md-4">
                            <div class="metric-card">
                                <div class="metric-icon text-success">
                                    <i class="fas fa-memory"></i>
                                </div>
                                <div class="metric-value">{round(psutil.virtual_memory().used / (1024**3), 2)} GB</div>
                                <div class="metric-label">Memory in Use of {round(psutil.virtual_memory().total / (1024**3), 2)} GB</div>
                            </div>
                        </div>
                        <div class="col-md-4">
                            <div class="metric-card">
                                <div class="metric-icon text-info">
                                    <i class="fas fa-hdd"></i>
                                </div>
                                <div class="metric-value">{len(drives_info)}</div>
                                <div class="metric-label">Detected Drives</div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Informações do Sistema -->
        <div class="card mb-4">
            <div class="card-header" data-bs-toggle="collapse" data-bs-target="#sistema-body" style="cursor: pointer;">
                <div class="d-flex justify-content-between align-items-center">
                    <h5 class="mb-0"><i class="fas fa-laptop me-2"></i>System Information</h5>
                    <i class="fas fa-chevron-down"></i>
                </div>
            </div>
            <div class="collapse" id="sistema-body">
                <div class="card-body">
                    <div class="row">
{"".join(f'''
                    <div class="col-md-6 mb-2">
                        <div class="d-flex align-items-center">
                            <span class="fw-bold me-2">{k}:</span>
                            <span>{v}</span>
                        </div>
                    </div>''' for k, v in system_info.items())}
                    </div>
                </div>
            </div>
        </div>

        <!-- Gráfico de Drives -->
        <div class="card mb-4">
            <div class="card-header" data-bs-toggle="collapse" data-bs-target="#drives-body" style="cursor: pointer;">
                <div class="d-flex justify-content-between align-items-center">
                    <h5 class="mb-0"><i class="fas fa-chart-bar me-2"></i>Disk Usage</h5>
                    <i class="fas fa-chevron-down"></i>
                </div>
            </div>
            <div class="collapse" id="drives-body">
                <div class="card-body">
                    {fig_drives.to_html(full_html=False, include_plotlyjs='cdn')}
                </div>
            </div>
        </div>

        <!-- Serviços Não-Windows -->
        <div class="card mb-4">
            <div class="card-header" data-bs-toggle="collapse" data-bs-target="#servicos-body" style="cursor: pointer;">
                <div class="d-flex justify-content-between align-items-center">
                    <h5 class="mb-0"><i class="fas fa-cogs me-2"></i>Non-Windows Services ({len(non_windows_services)} found)</h5>
                    <i class="fas fa-chevron-down"></i>
                </div>
            </div>
            <div class="collapse" id="servicos-body">
                <div class="card-body">
                    <div class="alert alert-info" role="alert">
                        <i class="fas fa-info-circle me-2"></i>
                        Services identified as non-Windows.
                        Total non-Windows services: {len(non_windows_services)}
                    </div>
                    <div class="mb-3">
                        <div class="input-group">
                            <span class="input-group-text"><i class="fas fa-search"></i></span>
                            <input type="text" class="form-control table-search" data-target="table_serv" placeholder="Search services...">
                        </div>
                    </div>
                    {df_serv.to_html(classes="display table table-striped", index=False, table_id='table_serv')}
                </div>
            </div>
        </div>

    <!-- Top Processes -->
        <div class="card mb-4">
            <div class="card-header" data-bs-toggle="collapse" data-bs-target="#processos-body" style="cursor: pointer;">
                <div class="d-flex justify-content-between align-items-center">
                    <h5 class="mb-0"><i class="fas fa-tasks me-2"></i>Top Processes (by CPU)</h5>
                    <i class="fas fa-chevron-down"></i>
                </div>
            </div>
            <div class="collapse" id="processos-body">
                <div class="card-body">
                    <div class="mb-3">
                        <div class="input-group">
                            <span class="input-group-text"><i class="fas fa-search"></i></span>
                            <input type="text" class="form-control table-search" data-target="table_proc" placeholder="Search processes...">
                        </div>
                    </div>
                    {df_proc.head(200).to_html(classes="display table table-striped", index=False, table_id='table_proc')}
                </div>
            </div>
        </div>

    <!-- Installed Programs -->
        <div class="card mb-4">
            <div class="card-header" data-bs-toggle="collapse" data-bs-target="#programas-body" style="cursor: pointer;">
                <div class="d-flex justify-content-between align-items-center">
                    <h5 class="mb-0"><i class="fas fa-box me-2"></i>Installed Programs</h5>
                    <i class="fas fa-chevron-down"></i>
                </div>
            </div>
            <div class="collapse" id="programas-body">
                <div class="card-body">
                    <div class="mb-3">
                        <div class="input-group">
                            <span class="input-group-text"><i class="fas fa-search"></i></span>
                            <input type="text" class="form-control table-search" data-target="table_prog" placeholder="Search programs...">
                        </div>
                    </div>
                    {df_prog.head(300).to_html(classes="display table table-striped", index=False, table_id='table_prog')}
                </div>
            </div>
        </div>

        <!-- Files Found -->
        <div class="card mb-4">
            <div class="card-header" data-bs-toggle="collapse" data-bs-target="#arquivos-body" style="cursor: pointer;">
                <div class="d-flex justify-content-between align-items-center">
                    <h5 class="mb-0"><i class="fas fa-file me-2"></i>Files Found ({len(files_list)} files)</h5>
                    <i class="fas fa-chevron-down"></i>
                </div>
            </div>
            <div class="collapse" id="arquivos-body">
                <div class="card-body">
                    <div class="mb-3">
                        <div class="input-group">
                            <span class="input-group-text"><i class="fas fa-search"></i></span>
                            <input type="text" class="form-control table-search" data-target="table_files" placeholder="Search files...">
                        </div>
                    </div>
                    {df_files.to_html(classes="display table table-striped", index=False, table_id='table_files')}
                </div>
            </div>
        </div>

        <footer class="text-center text-muted mt-4">
            <p><i class="fas fa-info-circle me-1"></i>Report generated automatically. CSVs saved to outputs/</p>
        </footer>
    </div>
</div>
</body>
</html>"""

output_html = os.path.join(OUTPUT_DIR, "report_visual.html")
with open(output_html, "w", encoding="utf-8") as f:
    f.write(html)

print(f"\n✅ Report generated: {output_html}")
print(f"Raw CSV files were saved in: {OUTPUT_DIR}")