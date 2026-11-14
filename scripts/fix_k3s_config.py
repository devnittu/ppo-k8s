import os
import subprocess

os.makedirs('/etc/rancher/k3s', exist_ok=True)
config_path = '/etc/rancher/k3s/config.yaml'
current = ''
if os.path.exists(config_path):
    with open(config_path, 'r') as f:
        current = f.read()

if 'write-kubeconfig-mode' not in current:
    with open(config_path, 'a') as f:
        f.write('\nwrite-kubeconfig-mode: "0644"\n')

os.system('chmod 644 /etc/rancher/k3s/k3s.yaml 2>/dev/null || true')
subprocess.run(['kubectl', 'delete', 'pod', 'demo-app-6589db4f77-f7pf7', '-n', 'autoscaling-demo'], check=False)
print("Configured k3s 0644 mode and cleaned pods.")
