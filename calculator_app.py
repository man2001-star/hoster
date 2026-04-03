import csv
import io
import os
from datetime import datetime, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

S3_BUCKET_NAME = os.getenv("AWS_S3_BUCKET", "")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
OPERATION_CHOICES = [
    {"value": "+", "label": "+"},
    {"value": "-", "label": "-"},
    {"value": "*", "label": "×"},
    {"value": "/", "label": "÷"},
]
OPERATION_ALIASES = {
    "add": "+",
    "+": "+",
    "subtract": "-",
    "-": "-",
    "multiply": "*",
    "*": "*",
    "divide": "/",
    "/": "/",
}

OPERATION_CHOICES = [
    {"value": "+", "label": "+"},
    {"value": "-", "label": "-"},
    {"value": "*", "label": "x"},
    {"value": "%", "label": "%"},
]
OPERATION_ALIASES = {
    "add": "+",
    "+": "+",
    "subtract": "-",
    "-": "-",
    "multiply": "*",
    "x": "*",
    "*": "*",
    "modulo": "%",
    "%": "%",
}

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Python Calculator</title>
    <style>
        body {
            font-family: Arial, sans-serif;
            background: #f4f7fb;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            margin: 0;
            padding: 16px;
        }
        .card {
            width: 100%;
            max-width: 460px;
            background: #ffffff;
            border-radius: 12px;
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.12);
            padding: 24px;
        }
        h1 {
            margin-top: 0;
            text-align: center;
        }
        label {
            display: block;
            margin-top: 12px;
            margin-bottom: 6px;
            font-weight: 600;
        }
        input, button {
            width: 100%;
            padding: 10px;
            border: 1px solid #ccd5e0;
            border-radius: 8px;
            box-sizing: border-box;
        }
        .operation-buttons {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 10px;
            margin-top: 4px;
        }
        .operation-option {
            position: relative;
        }
        .operation-option input {
            position: absolute;
            opacity: 0;
            pointer-events: none;
        }
        .operation-option label {
            margin: 0;
            padding: 10px 0;
            text-align: center;
            border: 1px solid #ccd5e0;
            border-radius: 8px;
            background: #f8fafc;
            cursor: pointer;
            transition: all 0.2s ease;
        }
        .operation-option input:checked + label {
            background: #0b6bcb;
            color: white;
            border-color: #0b6bcb;
        }
        button {
            margin-top: 16px;
            background: #0b6bcb;
            color: white;
            border: none;
            cursor: pointer;
            font-size: 16px;
        }
        button:hover {
            background: #0957a5;
        }
        .secondary-button {
            background: #12734a;
        }
        .secondary-button:hover {
            background: #0d5d3b;
        }
        .message {
            margin-top: 18px;
            padding: 12px;
            border-radius: 8px;
            font-weight: 600;
            text-align: center;
        }
        .result {
            background: #eef6ff;
        }
        .success {
            background: #eaf8ef;
            color: #0d5d3b;
        }
        .error {
            background: #fff0f1;
            color: #b00020;
        }
        .hint {
            margin-top: 14px;
            font-size: 14px;
            color: #4c5b6b;
            text-align: center;
        }
        .details {
            margin-top: 10px;
            font-size: 14px;
            color: #334155;
            word-break: break-word;
        }
    </style>
</head>
<body>
    <div class="card">
        <h1>Sample Calculator</h1>
        <form method="post" action="/">
            <label for="num1">First Number</label>
            <input id="num1" name="num1" type="number" step="any" required value="{{ num1 }}">

            <label for="operation">Operation</label>
            <div class="operation-buttons" id="operation">
                {% for choice in operation_choices %}
                <div class="operation-option">
                    <input
                        id="operation-{{ loop.index }}"
                        name="operation"
                        type="radio"
                        value="{{ choice.value }}"
                        {% if operation == choice.value %}checked{% endif %}
                    >
                    <label for="operation-{{ loop.index }}">{{ choice.label }}</label>
                </div>
                {% endfor %}
            </div>

            <label for="num2">Second Number</label>
            <input id="num2" name="num2" type="number" step="any" required value="{{ num2 }}">

            <button type="submit">Calculate</button>
        </form>

        {% if result is not none %}
        <div class="message result">Result: {{ result }}</div>

        <form method="post" action="/export">
            <input type="hidden" name="num1" value="{{ num1 }}">
            <input type="hidden" name="num2" value="{{ num2 }}">
            <input type="hidden" name="operation" value="{{ operation }}">
            <input type="hidden" name="result" value="{{ result }}">
            <button type="submit" class="secondary-button">Export CSV To S3</button>
        </form>
        {% endif %}

        {% if success %}
        <div class="message success">{{ success }}</div>
        {% endif %}

        {% if upload_details %}
        <div class="details">{{ upload_details }}</div>
        {% endif %}

        {% if error %}
        <div class="message error">{{ error }}</div>
        {% endif %}

        <div class="hint">
            Configure <strong>AWS_S3_BUCKET</strong> and optional <strong>AWS_REGION</strong> on the EC2 instance.
        </div>
    </div>
</body>
</html>
"""


def calculate(num1: float, num2: float, operation: str) -> float:
    operation_symbol = OPERATION_ALIASES.get(operation)

    if operation_symbol == "+":
        return num1 + num2
    if operation_symbol == "-":
        return num1 - num2
    if operation_symbol == "*":
        return num1 * num2
    if operation_symbol == "%":
        if num2 == 0:
            raise ValueError("Modulo by zero is not allowed.")
        return num1 % num2
    if operation_symbol == "/":
        if num2 == 0:
            raise ValueError("Division by zero is not allowed.")
        return num1 / num2
    raise ValueError("Invalid operation selected.")


def build_csv_content(num1: float, num2: float, operation: str, result: float) -> str:
    timestamp = datetime.now(timezone.utc).isoformat()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["timestamp_utc", "num1", "operation", "num2", "result"])
    writer.writerow([timestamp, num1, operation, num2, result])
    return buffer.getvalue()


def upload_csv_to_s3(csv_content: str) -> tuple[str, str]:
    if not S3_BUCKET_NAME:
        raise ValueError("AWS_S3_BUCKET environment variable is not set.")

    s3_client = boto3.client("s3", region_name=AWS_REGION)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    object_key = f"calculator-exports/calculation-{timestamp}.csv"

    s3_client.put_object(
        Bucket=S3_BUCKET_NAME,
        Key=object_key,
        Body=csv_content.encode("utf-8"),
        ContentType="text/csv",
    )

    return object_key, f"s3://{S3_BUCKET_NAME}/{object_key}"


def render_home(**context):
    defaults = {
        "result": None,
        "error": "",
        "success": "",
        "upload_details": "",
        "num1": "",
        "num2": "",
        "operation": "+",
        "operation_choices": OPERATION_CHOICES,
    }
    defaults.update(context)
    return render_template_string(
        HTML_TEMPLATE,
        **defaults,
    )


@app.route("/", methods=["GET", "POST"])
def home():
    if request.method == "GET":
        return render_home()

    num1 = request.form.get("num1", "")
    num2 = request.form.get("num2", "")
    operation = request.form.get("operation", "+")

    try:
        result = calculate(float(num1), float(num2), operation)
        return render_home(num1=num1, num2=num2, operation=operation, result=result)
    except ValueError as exc:
        return render_home(num1=num1, num2=num2, operation=operation, error=str(exc))


@app.route("/export", methods=["POST"])
def export():
    num1 = request.form.get("num1", "")
    num2 = request.form.get("num2", "")
    operation = request.form.get("operation", "+")

    try:
        result = request.form.get("result", "")
        if result == "":
            result = calculate(float(num1), float(num2), operation)
        result_value = float(result)
        csv_content = build_csv_content(float(num1), float(num2), operation, result_value)
        object_key, s3_uri = upload_csv_to_s3(csv_content)
        return render_home(
            num1=num1,
            num2=num2,
            operation=operation,
            result=result_value,
            success="Calculation exported successfully.",
            upload_details=f"Uploaded to {s3_uri} (object key: {object_key})",
        )
    except ValueError as exc:
        return render_home(num1=num1, num2=num2, operation=operation, error=str(exc))
    except (BotoCoreError, ClientError) as exc:
        return render_home(
            num1=num1,
            num2=num2,
            operation=operation,
            error=f"S3 upload failed: {exc}",
        )


@app.route("/api/calculate", methods=["POST"])
def api_calculate():
    data = request.get_json(silent=True) or {}

    try:
        num1 = float(data["num1"])
        num2 = float(data["num2"])
        operation = data["operation"]
        result = calculate(num1, num2, operation)
        return jsonify({"result": result})
    except KeyError:
        return jsonify({"error": "num1, num2, and operation are required."}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/export", methods=["POST"])
def api_export():
    data = request.get_json(silent=True) or {}

    try:
        num1 = float(data["num1"])
        num2 = float(data["num2"])
        operation = data["operation"]
        result = calculate(num1, num2, operation)
        csv_content = build_csv_content(num1, num2, operation, result)
        object_key, s3_uri = upload_csv_to_s3(csv_content)
        return jsonify(
            {
                "message": "Calculation exported successfully.",
                "result": result,
                "s3_uri": s3_uri,
                "object_key": object_key,
            }
        )
    except KeyError:
        return jsonify({"error": "num1, num2, and operation are required."}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except (BotoCoreError, ClientError) as exc:
        return jsonify({"error": f"S3 upload failed: {exc}"}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
