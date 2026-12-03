from app import create_app

app = create_app()

if __name__ == "__main__":
    # threaded=True: SSE (canlı kur akışı) için gerekecek
    app.run(debug=True, threaded=True, port=5001)
