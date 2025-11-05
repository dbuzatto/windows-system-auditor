import subprocess
import json
from datetime import datetime



def get_services():
    """Collect Windows services using PowerShell and return non-Windows services.

    Returns a list of dicts with keys: 'name', 'display_name', 'binpath', 'state'
    """
    print("Collecting services...")

    # Use PowerShell to fetch services (returns JSON)
    ps_cmd = (
        'powershell -NoProfile -Command '
        '"Get-CimInstance -ClassName Win32_Service | Select-Object Name,DisplayName,PathName,State | ConvertTo-Json"'
    )
    output = subprocess.run(ps_cmd, shell=True, capture_output=True, text=True).stdout

    services = []
    try:
        data_json = json.loads(output)
    except Exception:
        # If parsing fails, print raw output for debugging
        print("PowerShell output (non-JSON):")
        print(output[:2000])
        return []

    # Can be a list or a single object
    objects = data_json if isinstance(data_json, list) else [data_json]

    for item in objects:
        name = item.get('Name', '') or ''
        display_name = item.get('DisplayName', '') or ''
        binpath = (item.get('PathName') or '').strip('"')
        raw_state = (item.get('State') or '')

        if raw_state.lower() == 'running':
            state = 'Running'
        elif raw_state.lower() == 'stopped':
            state = 'Stopped'
        else:
            state = 'Unknown'

        print("\n" + "=" * 50)
        print("Name:", name)
        print("Display:", display_name)
        print("Path:", binpath)
        print("State:", state)

        # Heuristic: consider typical Windows service paths as Windows services
        is_windows = (
            '\\windows\\' in binpath.lower() or
            '\\system32\\' in binpath.lower() or
            'svchost.exe' in binpath.lower() or
            not binpath  # ignore services without a path
        )

        if not is_windows:
            print("-> NOT a Windows service")
            services.append({
                'name': name,
                'display_name': display_name,
                'binpath': binpath,
                'state': state
            })
        else:
            print("-> Windows service, skipping")

    return services


if __name__ == '__main__':
    services = get_services()
    print("\n=== Non-Windows Services Found ===")
    for s in services:
        print("\nName:", s['name'])
        print("Display:", s['display_name'])
        print("Path:", s['binpath'])
        print("State:", s['state'])
        print("-" * 50)

# Backwards-compatible alias: old import name
get_servicos = get_services
