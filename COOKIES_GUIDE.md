# YouTube Bot Detection - How to Fix

## 🔍 **Root Cause**

YouTube is blocking your downloads because it detects automated access (bot detection). This is a security measure YouTube uses to prevent scraping.

**Why it happens:**
- YouTube sees requests coming from a server without browser cookies
- No authentication/session data = treated as a bot
- YouTube requires cookies to verify you're a real user

## ✅ **Solutions (Choose One)**

### **Solution 1: Export Cookies from Your Browser (Recommended)**

#### Step 1: Export Cookies on Your Local Machine

**Option A: Using Browser Extension (Easiest)**
1. Install browser extension:
   - Chrome: "Get cookies.txt LOCALLY" 
   - Firefox: "cookies.txt"
2. Go to youtube.com and make sure you're logged in
3. Click the extension icon
4. Export cookies for `youtube.com`
5. Save as `cookies.txt`

**Option B: Using yt-dlp (Command Line)**
```bash
# On your local machine (where you have browser access)
yt-dlp --cookies-from-browser chrome --cookies cookies.txt "https://www.youtube.com"
```

#### Step 2: Upload Cookies to Server
```bash
# From your local machine, upload to server
scp cookies.txt user@your-server:/root/youtubeArchive/
```

#### Step 3: Configure in Streamlit
1. Open the Streamlit app
2. In the sidebar, find "YouTube Configuration"
3. Enter the path: `/root/youtubeArchive/cookies.txt`
4. Click "Start Archiving"

---

### **Solution 2: Use Browser Cookies Directly (If Server Has Browser Access)**

If your server has Chrome/Firefox installed and you can access it:

1. In Streamlit sidebar, check "Use cookies from browser"
2. This will extract cookies automatically from Chrome

**Note:** This only works if:
- Chrome/Firefox is installed on the server
- You have access to the browser profile
- You're logged into YouTube in that browser

---

### **Solution 3: Use Environment Variable**

Set the cookies file path as an environment variable:

```bash
export YT_COOKIES_FILE=/root/youtubeArchive/cookies.txt
```

Then restart Streamlit - it will auto-detect the path.

---

## 🛠️ **Quick Test**

Test if cookies work:

```bash
cd /root/youtubeArchive
yt-dlp --cookies cookies.txt "https://www.youtube.com/watch?v=dQw4w9WgXcQ" --skip-download
```

If this works without bot errors, your cookies are valid!

---

## ⚠️ **Important Notes**

1. **Cookies Expire**: YouTube cookies expire after some time. You may need to re-export them periodically.

2. **Stay Logged In**: Make sure you're logged into YouTube when exporting cookies.

3. **Cookie Format**: Must be in Netscape cookie format (cookies.txt). Most browser extensions export in this format.

4. **Privacy**: Cookies contain your session data. Keep them secure and don't share them.

---

## 🔧 **Troubleshooting**

**Problem: Still getting bot detection errors**
- ✅ Verify cookies file exists: `ls -la /root/youtubeArchive/cookies.txt`
- ✅ Check file is not empty: `wc -l cookies.txt` (should have multiple lines)
- ✅ Verify path in Streamlit matches actual file location
- ✅ Try re-exporting cookies (they may have expired)

**Problem: "Cookies file not found"**
- ✅ Use absolute path: `/root/youtubeArchive/cookies.txt`
- ✅ Check file permissions: `chmod 644 cookies.txt`

**Problem: Browser cookies not working**
- ✅ Make sure Chrome/Firefox is installed
- ✅ Check if you have access to browser profile
- ✅ Try using cookies file instead

---

## 📝 **Example Workflow**

```bash
# 1. On your local machine, export cookies
yt-dlp --cookies-from-browser chrome --cookies cookies.txt "https://www.youtube.com"

# 2. Upload to server
scp cookies.txt root@your-server:/root/youtubeArchive/

# 3. In Streamlit, enter path:
/root/youtubeArchive/cookies.txt

# 4. Start archiving!
```

