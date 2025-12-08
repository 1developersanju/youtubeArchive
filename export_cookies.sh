#!/bin/bash
# Helper script to export YouTube cookies using yt-dlp

echo "YouTube Cookie Exporter"
echo "======================"
echo ""
echo "This script will export cookies from your browser to use with yt-dlp."
echo ""

# Check if yt-dlp is available
if ! command -v yt-dlp &> /dev/null; then
    echo "Error: yt-dlp is not installed or not in PATH"
    exit 1
fi

# Default browser
BROWSER="chrome"
if [ "$1" != "" ]; then
    BROWSER="$1"
fi

OUTPUT_FILE="cookies.txt"

echo "Exporting cookies from $BROWSER..."
echo "Output file: $OUTPUT_FILE"
echo ""

# Try to export cookies (this will fail if browser is not accessible, but that's okay)
yt-dlp --cookies-from-browser "$BROWSER" --cookies "$OUTPUT_FILE" "https://www.youtube.com" 2>&1 | head -20

if [ -f "$OUTPUT_FILE" ]; then
    SIZE=$(wc -c < "$OUTPUT_FILE")
    if [ "$SIZE" -gt 0 ]; then
        echo ""
        echo "✅ Success! Cookies exported to: $OUTPUT_FILE"
        echo "File size: $SIZE bytes"
        echo ""
        echo "Next steps:"
        echo "1. In the Streamlit app sidebar, enter this path: $(pwd)/$OUTPUT_FILE"
        echo "2. Or set the environment variable: export YT_COOKIES_FILE=$(pwd)/$OUTPUT_FILE"
    else
        echo ""
        echo "⚠️ Warning: Cookie file created but appears empty"
        echo "You may need to:"
        echo "1. Be logged into YouTube in your browser"
        echo "2. Use a different browser (firefox, edge, etc.)"
        echo "3. Export cookies manually using a browser extension"
    fi
else
    echo ""
    echo "❌ Failed to export cookies"
    echo ""
    echo "Alternative methods:"
    echo "1. Use a browser extension like 'Get cookies.txt LOCALLY'"
    echo "2. Try a different browser: ./export_cookies.sh firefox"
    echo "3. Try: ./export_cookies.sh edge"
    echo "4. Try: ./export_cookies.sh safari"
fi

