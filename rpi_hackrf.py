from fastapi.responses import JSONResponse
from fastapi import FastAPI, Request
from pydantic import BaseModel
import json
import subprocess
from datetime import datetime
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
import os, time
import signal
from thermal_stream import ThermalCamera
import threading
from fastapi.responses import StreamingResponse
import tempfile

app = FastAPI()

templates = Jinja2Templates(directory="./")
#thermal_cam = ThermalCamera()
camera_thread = None
thermal_cam = None
camera_available = False

thread_stop_flag = False


network_process = None
network_stop_flag = False
network_running = False
network_result = None


latest_frame = None
frame_lock = threading.Lock()

def camera_loop():
    global thread_stop_flag, latest_frame

    while not thread_stop_flag:
        frame = thermal_cam.get_frame()

        if frame:
            with frame_lock:
                latest_frame = frame

        time.sleep(0.05)

def generate_thermal_stream():
    global latest_frame

    while True:
        with frame_lock:
            frame = latest_frame

        if frame:
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')

        time.sleep(0.05)


# ---------- Models ----------
class CommandRequest(BaseModel):
    mode: str            # "network" or "camera"
    action: str          # "connect", "disconnect", "start_stream", "stop_stream"
    payload: dict = {}   # optional extra data

# ---------- Helpers ----------
network_process = None
network_logfile = None

def run_network_script(script):
    global network_process

    network_process = subprocess.Popen(
        script,
        shell=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        preexec_fn=os.setsid
    )

    output_lines = []

    for line in network_process.stdout:
        output_lines.append(line.strip())

    network_process.wait()
    return output_lines

def network_worker(full_list):
    global network_stop_flag, network_running, network_result

    network_running = True
    network_result = None

    for script in full_list:
        print(script)

        if network_stop_flag:
            print("Scan stopped before running:", script)
            break

      #  print("Running:", script)
        output = run_network_script(script)
        last = script.split('_')[-1][:-3]

        if network_stop_flag:
            print("Scan stopped during:", script)
            break

        # Check detection
        for line in output:
            #print(line)
            if "Detected" in line:
                network_result = f"Device Found in band {last}"
                network_running = False
                return
            elif "HACKRF device not FOUND!" in line:
                network_result = f"HackRF not connected"
                network_running = False
                return

    if not network_stop_flag:
        network_result = "No Device Found"

    network_running = False


def run_network_script1(script):
    global network_process

    # If already running, do nothing
    if network_process and network_process.poll() is None:
        print("Network terminal already running")
        return
    network_logfile = tempfile.NamedTemporaryFile(prefix="network_", suffix=".log", delete=False)
    logfile_path = network_logfile.name
  #  print("Starting network scan in terminal:", script)

    network_process = subprocess.Popen(
        ["xterm", "-e", f"{script} | tee {logfile_path}"],
        preexec_fn=os.setsid
    )
    network_process.wait()

    return logfile_path

def kill_network_script():
    global network_process, network_stop_flag

    network_stop_flag = True  # <-- THIS IS CRITICAL

    if network_process and network_process.poll() is None:
#        print("Killing network process and all its children")
        os.killpg(os.getpgid(network_process.pid), signal.SIGKILL)
        network_process = None



def kill_all():

#    print("Killing all network and camera processes")
    kill_network_script()
#    subprocess.run("pkill -f start_camera", shell=True)
    stop_camera()


# camera_control.py
camera_process = None
def start_camera():
    global camera_thread, thread_stop_flag, thermal_cam, camera_available

    try:
        if thermal_cam is None:
            thermal_cam = ThermalCamera()

        camera_available = True

    except Exception as e:
        print("Camera init failed:", e)
        camera_available = False
        return False  # IMPORTANT

    if camera_thread is None or not camera_thread.is_alive():
        thread_stop_flag = False
        thermal_cam.start()
        camera_thread = threading.Thread(target=camera_loop, daemon=True)
        camera_thread.start()

    return True


def stop_camera():
    """Stop the camera streaming thread"""
    global camera_thread, thread_stop_flag, thermal_cam
    if camera_thread and camera_thread.is_alive():
        thread_stop_flag = True
        thermal_cam.stop()  # stop streaming flag
        camera_thread.join()
        camera_thread = None
       # print("Camera stopped.")
# ---------- Routes ----------
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {"request": request}
    )


@app.post("/mode")
async def mode_change(request: Request):
    data = await request.json()
    mode = data.get("mode")
    #print(mode)
    kill_network_script()
    #try:
    stop_camera()
    #except:
     #   pass

   # print("kill networks and camera")

    # # 1️⃣ Stop everything first
    kill_all()

@app.post("/action")
async def action_change(request: Request):
    global network_stop_flag
    data = await request.json()
    mode = data.get("mode")
    action = data.get("action")
   # print(action, mode)

    if mode=="networks":
        if action=="1":
            full_list = ["bash fast_band_40.sh",
                         "bash fast_band_3.sh",
                         "bash fast_band_8.sh",
                         "bash fast_band_7.sh",
                         "bash fast_band_5.sh",
                         "bash fast_band_28.sh",
                         "bash fast_band_1.sh",
                         "bash fast_band_41.sh"]
            network_stop_flag = False

            thread = threading.Thread(
                target=network_worker,
                args=(full_list,),
                daemon=True
            )
            thread.start()

            return {"status": "started"}
        elif action=="2":
            full_list = ["bash  band_1.sh",
                         "bash  band_3.sh",
                         "bash  band_5.sh",
                         "bash  band_7.sh",
                         "bash  band_8.sh",
                         "bash  band_28.sh",
                         "bash  band_40.sh",
                         "bash  band_41.sh"]
            network_stop_flag = False

            thread = threading.Thread(
                target=network_worker,
                args=(full_list,),
                daemon=True
            )
            thread.start()

            return {"status": "started"}
        else:
            full_list = ["bash  full_band.sh"]
            network_stop_flag = False

            thread = threading.Thread(
                target=network_worker,
                args=(full_list,),
                daemon=True
            )
            thread.start()

            return {"status": "started"}

    else:
        if action==1:
   #         print("camera on")
            start_camera()
        else:
   #         print("camera off")
            stop_camera()

    print("kill networks and camera")

@app.get("/scan_status")
def scan_status():
    return {
        "running": network_running,
        "result": network_result
    }


@app.get("/thermal_feed")
def thermal_feed():
    if not camera_available:
        return JSONResponse(
            status_code=400,
            content={"error": "Camera not connected"}
        )

    return StreamingResponse(
        generate_thermal_stream(),
        media_type='multipart/x-mixed-replace; boundary=frame'
    )

@app.post("/thermal/start")
def start_thermal():
    success = start_camera()

    if not success:
        return {"success": False, "error": "Camera not connected"}

    return {"success": True}


@app.post("/thermal/stop")
def stop_thermal():
    stop_camera()
    return {"success": True}
