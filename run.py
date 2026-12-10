#!/usr/bin/env python
"""
WTP Simulator Launcher
======================
Checks dependencies and launches the Streamlit app with helpful feedback.
"""

import sys
import subprocess
import importlib
import os

REQUIRED_PACKAGES = [
    "streamlit",
    "pandas",
    "plotly",
    "reportlab",
]

OPTIONAL_PACKAGES = [
    "pytest",
]

def check_python_version():
    """Verify Python version is 3.9+"""
    version = sys.version_info
    if version.major < 3 or (version.major == 3 and version.minor < 9):
        print(f"[ERROR] Python 3.9+ required, found {version.major}.{version.minor}")
        return False
    print(f"[OK] Python {version.major}.{version.minor}.{version.micro}")
    return True

def check_package(pkg_name, min_version=None):
    """Check if a package is installed and optionally meets minimum version."""
    try:
        module = importlib.import_module(pkg_name)
        version = getattr(module, "__version__", "unknown")
        if min_version:
            from packaging import version as pkg_version
            if pkg_version.parse(version) < pkg_version.parse(min_version):
                print(f"[WARN] {pkg_name} {version} < {min_version} (recommended)")
                return False
        print(f"[OK] {pkg_name} {version}")
        return True
    except ImportError:
        print(f"[MISSING] {pkg_name} NOT INSTALLED")
        return False

def install_missing(packages):
    """Install missing packages via pip."""
    print(f"\n[INSTALL] Installing {len(packages)} missing package(s)...")
    try:
        subprocess.check_call([
            sys.executable, "-m", "pip", "install", "--quiet"
        ] + packages)
        print("[OK] Installation complete")
        return True
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] Installation failed: {e}")
        return False

def main():
    print("=" * 60)
    print("WTP Simulator - Water Treatment Design Tool")
    print("=" * 60)

    # Check Python version
    if not check_python_version():
        sys.exit(1)

    # Check required packages
    print("\n[CHECK] Checking dependencies...")
    missing = []
    for pkg in REQUIRED_PACKAGES:
        if not check_package(pkg):
            missing.append(pkg)

    # Check optional packages
    for pkg in OPTIONAL_PACKAGES:
        check_package(pkg)

    # Install missing packages
    if missing:
        print(f"\n[WARN] Missing required packages: {', '.join(missing)}")
        response = input("Install them now? [Y/n]: ").strip().lower()
        if response in ("", "y", "yes"):
            if not install_missing(missing):
                sys.exit(1)
        else:
            print("[ERROR] Cannot run without required packages")
            sys.exit(1)

    # Verify we're in the right directory
    script_dir = os.path.dirname(os.path.abspath(__file__))
    app_path = os.path.join(script_dir, "app.py")
    if not os.path.exists(app_path):
        print(f"[ERROR] app.py not found at {app_path}")
        sys.exit(1)

    # Launch Streamlit
    print("\nLaunching Streamlit...")
    print(f"   App: {app_path}")
    print("   Press Ctrl+C to stop\n")

    try:
        # Use the same Python interpreter
        os.chdir(script_dir)
        subprocess.run([
            sys.executable, "-m", "streamlit", "run", "app.py",
            "--server.headless", "false",
            "--browser.gatherUsageStats", "false",
        ], check=True)
    except KeyboardInterrupt:
        print("\n👋 Stopped by user")
    except subprocess.CalledProcessError as e:
        print(f"\n[ERROR] Streamlit exited with error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()