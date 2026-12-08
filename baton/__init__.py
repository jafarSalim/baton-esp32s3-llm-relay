"""Baton: hand an unfinished LLM answer from one model to the next, mid-sentence.

This package is the reference implementation (and a PC server) of what the ESP32-S3 firmware
does: provider adapters with streaming, the relay engine that detects a stream that ended
early (quota, rate limit, length cap, dropped connection), the continuation request, and the
seam stitcher that joins the two halves without repeating or losing a word."""
__version__ = "1.0.0"
