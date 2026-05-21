from flask import Flask, request, jsonify, render_template, request, Response
import subprocess
import threading
import shlex
import os
import time
import re
import json

app = Flask(__name__)

@app.route("/")
def main():
    return render_template("main.html")

@app.route("/index")
def index_page():
    return render_template("index.html")

@app.route("/pvp")
def pvp_page():
    return render_template("pvp.html")

@app.route("/pve")
def pve_page():
    return render_template("pve.html")

@app.route("/eve")
def eve_page():
    return render_template("eve.html")

@app.route("/review")
def review_page():
    return render_template("review.html")

katago = None

def start_katago():
    global katago
    if katago is None:
        katago = subprocess.Popen(
            ["./KataGo/cpp/katago", "gtp",
             "-model", "./KataGo/models/model.bin.gz",
             "-config", "./KataGo/cpp/configs/gtp_example.cfg"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            bufsize=1
        )

def send_command(cmd, one_line=False):
    global katago
    if katago is None:
        return []

    katago.stdin.write(cmd + "\n")
    katago.stdin.flush()

    lines = []
    while True:
        line = katago.stdout.readline()
        if not line:
            break
        line = line.strip()
        if line == "":
            break
        lines.append(line)
        if one_line:
            break
    return lines


@app.route("/connect_ai", methods=["POST"])
def connect_ai():
    """Start the KataGo process"""
    start_katago()
    return jsonify({"status": "ok", "msg": "KataGo Connect"})


@app.route("/send_gtp", methods=["POST"])
def send_gtp():
    """Send arbitrary GTP commands"""
    global katago
    if katago is None:
        return jsonify({"error": "KataGo not started"})

    cmd = request.json.get("cmd")
    if not cmd:
        return jsonify({"error": "Missing command"})

    output = send_command(cmd)
    return jsonify({"response": output})


@app.route("/start_game", methods=["POST"])
def start_game():
    """Initialize the chessboard"""
    global katago
    if katago is None:
        return jsonify({"error": "KataGo not started"})

    data = request.json
    player_color = data.get("player_color", "B")

    send_command("boardsize 19")
    send_command("clear_board")
    send_command("komi 7.5")

    board_output = send_command("showboard")
    print("=== [start_game] Initialize the chessboard ===")
    for l in board_output:
        print(l)

    ai_color = "B" if player_color == "W" else "W"
    first_move = None

    if player_color == "W":
        res = send_command("genmove B")
        print("=== [start_game] AI first ===", res)
        for line in res:
            if line.startswith("="):
                first_move = line[1:].strip()

    return jsonify({
        "status": "ok",
        "ai_color": ai_color,
        "ai_first_move": first_move,
        "board": board_output
    })


@app.route("/ai_move", methods=["POST"])
def ai_move():
    """The player makes a move, and the AI ​​takes another move."""
    global katago
    if katago is None:
        return jsonify({"error": "KataGo not started"})

    data = request.json
    color = data.get("color")
    move = data.get("move")

    if not color or not move:
        return jsonify({"error": "Missing parameters"})

    print("=== [ai_move] board before placing a move ===")
    for l in send_command("showboard"):
        print(l)

    res = send_command(f"play {color} {move}")
    if any(line.startswith("?") for line in res):
        return jsonify({"error": f"play Command failed: {res}"})

    print("=== [ai_move] board after placing a move ===")
    for l in send_command("showboard"):
        print(l)

    ai_color = "B" if color == "W" else "W"
    res = send_command(f"genmove {ai_color}")

    response = None
    for line in res:
        print("KataGo return:", line)
        if line.startswith("="):
            response = line[1:].strip()

    return jsonify({"ai_move": response, "ai_color": ai_color})

def fix_path(path: str) -> str:
    try:
        path = path.encode('utf-8').decode('unicode_escape')
    except Exception:
        pass
    return os.path.normpath(path)

engines = []

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STABILITY_DIR = os.path.abspath(BASE_DIR)

def fix_path(path: str) -> str:
    if not path:
        return path
    path = path.replace("\\", "/")
    if not os.path.isabs(path):
        path = os.path.join(STABILITY_DIR, path)
    return os.path.normpath(path)

@app.route("/set_engines", methods=["POST"])
def set_engines():
    global engines

    for e in engines:
        try:
            e.terminate()
            e.wait(timeout=2)
        except Exception:
            pass
    engines = []

    data = request.json or {}
    new_engines = data.get("engines", [])
    if not new_engines:
        return jsonify({"status": "error", "error": "No engine configuration provided"})

    for idx, eng in enumerate(new_engines):
        print(f"\n=== Start engine {idx} ===")
        print("Original JSON:", eng)

        name   = (eng.get("name") or f"engine{idx+1}").strip()
        model  = fix_path((eng.get("model") or "").strip())
        victim = fix_path((eng.get("victim_model") or "").strip())
        config = fix_path((eng.get("config") or "").strip())

        if not model or not config:
            return jsonify({"status": "error", "error": f"engine {name} Missing model or configuration file"})

        if name.lower() in ["attacker", "cyclic", "adv"]:  
            exe_path = os.path.join(STABILITY_DIR, "KataGo-custom/cpp/build-gpu/katago")
        else:
            exe_path = os.path.join(STABILITY_DIR, "KataGo/cpp/katago")

        cmd = [exe_path, "gtp", "-model", model, "-config", config]
        if victim:
            cmd.extend(["-victim-model", victim])

        print("Final startup command:", cmd)

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=".",
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                bufsize=1
            )
        except Exception as e:
            return jsonify({"status": "error", "error": f"engine {name} Startup failure: {e}"})

        time.sleep(1)
        if proc.poll() is not None:
            print(f"❌ engine {name} Exit immediately, return code: {proc.returncode}")
            for line in proc.stdout.readlines():
                print("Output:", line.strip())
            return jsonify({"status": "error", "error": f"engine {name} Startup failed, exited"})

        engines.append(proc)

    return jsonify({"status": "ok", "msg": f"Successful startup {len(engines)} engines"})


@app.route("/send_gtp_multi", methods=["POST"])
def send_gtp_multi():
    """Sends a GTP command to the specified engine"""
    global engines
    if not engines:
        return jsonify({"error": "No engines have been started yet"})

    data = request.json
    idx = data.get("engine", 0)
    cmd = data.get("cmd")

    if idx >= len(engines):
        return jsonify({"error": f"Engine index out of range (total {len(engines)})"})

    if not cmd:
        return jsonify({"error": "Missing command"})

    eng = engines[idx]
    eng.stdin.write(cmd + "\n")
    eng.stdin.flush()

    lines = []
    while True:
        line = eng.stdout.readline()
        if not line:
            break
        line = line.strip()
        if line == "":
            break
        lines.append(line)

    return jsonify({"response": lines, "engine": idx})

current_game = {
    "black": None,
    "white": None,
    "current": None,
    "moves": []
}

def send_gtp_to_engine(idx, cmd):
    """Sends a GTP command to the specified engine and returns the output"""
    global engines
    if idx >= len(engines):
        return []

    eng = engines[idx]
    eng.stdin.write(cmd + "\n")
    eng.stdin.flush()

    lines = []
    while True:
        line = eng.stdout.readline()
        if not line:
            break
        line = line.strip()
        if line == "":
            break
        lines.append(line)
    return lines

@app.route("/start_eve", methods=["POST"])
def start_eve():
    """Initialize EVE"""
    global engines, current_game
    if not engines:
        return jsonify({"error": "No started engines"})

    data = request.json
    black_idx = data.get("black_engine")
    white_idx = data.get("white_engine")

    if black_idx is None or white_idx is None:
        return jsonify({"error": "Missing black and white engine index"})
    if black_idx == white_idx:
        return jsonify({"error": "Black and white cannot be the same engine"})

    current_game = {
        "black": black_idx,
        "white": white_idx,
        "current": "B",
        "moves": []
    }

    for idx in [black_idx, white_idx]:
        send_gtp_to_engine(idx, "boardsize 19")
        send_gtp_to_engine(idx, "clear_board")
        send_gtp_to_engine(idx, "komi 7.5")
        send_gtp_to_engine(idx, "time_settings 0 1 0")

    return jsonify({"status": "ok", "msg": "EVE Game initialized"})

@app.route("/next_move", methods=["GET"])
def next_move():
    """EVE Mode"""
    global current_game
    if not current_game or current_game["black"] is None:
        return jsonify({"error": "Game not started"})

    color = current_game["current"]
    engine_idx = current_game["black"] if color == "B" else current_game["white"]

    res = send_gtp_to_engine(engine_idx, f"genmove {color}")
    move = None
    for line in res:
        if line.startswith("="):
            move = line[1:].strip()

    if not move:
        return jsonify({"error": f"{color} The engine did not return the move"})

    other_idx = current_game["white"] if color == "B" else current_game["black"]
    send_gtp_to_engine(other_idx, f"play {color} {move}")

    current_game["moves"].append((color, move))
    current_game["current"] = "W" if color == "B" else "B"

    return jsonify({"color": color, "move": move})

last_moves = []
current_index = 0

@app.route("/ai_review_init", methods=["POST"])
def ai_review_init():
    global last_moves, current_index
    data = request.get_json()
    last_moves = data.get("moves", [])
    current_index = data.get("currentIndex", 0)
    return "OK"

@app.route("/ai_review_stream")
def ai_review_stream():
    def generate():
        global current_index

        send_command("boardsize 19")
        send_command("clear_board")
        send_command("komi 7.5")

        step = 0
        for mv in last_moves:
            color = mv["color"]
            move = mv["move"]
            send_command(f"play {color} {move}")

            step += 1
            next_color = "B" if color == "W" else "W"

            katago.stdin.write(f"kata-analyze {next_color} 50\n")
            katago.stdin.flush()

            while True:
                line = katago.stdout.readline()
                if not line:
                    break
                line = line.strip()
                if line.startswith("info"):
                    m1 = re.search(r"winrate\s+([\d\.]+)", line)
                    m2 = re.search(r"scoreLead\s+([-]?\d+\.?\d*)", line)
                    if m1 and m2:
                        wr = float(m1.group(1))
                        score = float(m2.group(1))
                        is_current = 1 if step == current_index else 0
                        yield f"data: {step},{wr},{score},{is_current}\n\n"
                        break

    return Response(generate(), mimetype="text/event-stream")

if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)

