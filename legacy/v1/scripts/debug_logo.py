import base64

logo_path = r'd:\DU-AN-CAMERA\iconbanner.png'
with open(logo_path, 'rb') as f:
    raw = f.read()
b64 = base64.b64encode(raw).decode('ascii')

html_path = r'd:\DU-AN-CAMERA\slides.html'
with open(html_path, 'r', encoding='utf-8') as f:
    html = f.read()

# Fix the img tag - make sure style is correct with no border-radius issues
# Replace the entire school-logo div content
old_img = '<img src="data:image/png;base64,' + b64 + '" width="52" height="52" style="border-radius:50%;display:block;" alt="Logo truong">'
new_img = '<img src="data:image/png;base64,' + b64 + '" width="52" height="52" style="width:52px;height:52px;object-fit:contain;flex-shrink:0;" alt="Logo truong">'

if old_img in html:
    html = html.replace(old_img, new_img)
    print('Fixed img tag style')
else:
    # Try to find and fix whatever img tag is there
    import re
    img_pattern = r'<img src="data:image/png;base64,[^"]*"[^>]*>'
    matches = re.findall(img_pattern, html)
    print(f'Found {len(matches)} img tags with base64')
    if matches:
        print('Current tag:', matches[0][:100])
        html = re.sub(img_pattern,
            '<img src="data:image/png;base64,' + b64 + '" style="width:52px;height:52px;object-fit:contain;flex-shrink:0;" alt="Logo truong">',
            html)
        print('Replaced with corrected tag')

# Also fix the school-logo CSS to remove border from container
old_css = '.school-logo{position:fixed;top:12px;right:80px;z-index:200;display:flex;align-items:center;gap:8px;\n  background:rgba(5,8,15,.7);border:1px solid rgba(255,255,255,.1);\n  backdrop-filter:blur(12px);border-radius:10px;padding:4px 10px 4px 4px;}'
new_css = '.school-logo{position:fixed;top:12px;right:80px;z-index:200;display:flex;align-items:center;gap:8px;\n  background:rgba(5,8,15,.55);border:1px solid rgba(255,255,255,.06);\n  backdrop-filter:blur(12px);border-radius:10px;padding:3px 10px 3px 3px;}'

if old_css in html:
    html = html.replace(old_css, new_css)
    print('Fixed school-logo CSS')
else:
    print('CSS pattern not found exactly, trying regex')
    import re
    pattern = r'\.school-logo\{[^}]+\}'
    m = re.search(pattern, html)
    if m:
        print('Found CSS:', m.group()[:100])

with open(html_path, 'w', encoding='utf-8') as f:
    f.write(html)

print(f'File written: {len(html):,} chars')
print('DONE')
