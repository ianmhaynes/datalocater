#!/usr/bin/env python3
"""DataLocater — Launch Script"""
import subprocess, webbrowser, time, os, sys

def main():
    try:
        import flask
    except ImportError:
        print("Installing Flask...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "flask"])

    script_dir = os.path.dirname(os.path.abspath(__file__))
    print("\n" + "="*50)
    print("  DataLocater")
    print("  Starting at http://127.0.0.1:5000")
    print("="*50)

    server = subprocess.Popen([sys.executable, os.path.join(script_dir, "app.py")], cwd=script_dir)
    time.sleep(2)
    webbrowser.open("http://127.0.0.1:5000")

    try:
        server.wait()
    except KeyboardInterrupt:
        server.terminate()
        print("\nStopped.")

if __name__ == "__main__":
    main()
