from app import create_app

app = create_app()

if __name__ == "__main__":
    # threaded=True is required for the SSE live stream (/api/stream)
    app.run(debug=True, threaded=True, port=5001)
