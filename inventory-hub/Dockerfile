# Use a lightweight Python base: 3.11, as prod's TrueNAS app runs (Group 70b, D1;
# 3.9 was past its end of life)
FROM python:3.11-slim

# Set the working directory inside the container
WORKDIR /app

# Install the required libraries from requirements.txt, the same file prod's
# TrueNAS app installs from: Flask for the web, Requests for Spoolman, Pillow and
# freetype-py for the labels FCC draws (those two pinned there)
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy all files from your folder into the container
COPY . /app

# Expose the port we are using
EXPOSE 8000

# The new command to start the server (pointing to the NEW file)
CMD ["python", "app.py"]
