import base64, re

# Read logo and convert to base64
with open(r'd:\DU-AN-CAMERA\iconbanner.png', 'rb') as f:
    logo_b64 = base64.b64encode(f.read()).decode()

logo_img = '<img src="data:image/png;base64,' + logo_b64 + '" width="52" height="52" style="border-radius:50%;display:block;" alt="Logo truong">'

# Read slides.html
with open(r'd:\DU-AN-CAMERA\slides.html', 'r', encoding='utf-8') as f:
    html = f.read()

print(f'Original file: {len(html):,} chars')

# Find and replace the SVG logo inside .school-logo div
# The SVG starts with <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"
old_svg = re.search(r'<svg xmlns="http://www\.w3\.org/2000/svg"[^>]*>.*?</svg>', html, flags=re.DOTALL)
if old_svg:
    print(f'Found SVG at pos {old_svg.start()}-{old_svg.end()}')
    new_html = html[:old_svg.start()] + logo_img + html[old_svg.end():]
    print('SVG replaced with real logo img tag')
else:
    print('SVG not found, searching for school-logo section...')
    # Try to find SCHOOL_LOGO_SVG placeholder or the svg block
    idx = html.find('SCHOOL_LOGO_SVG')
    if idx >= 0:
        new_html = html.replace('SCHOOL_LOGO_SVG', logo_img)
        print('Replaced SCHOOL_LOGO_SVG placeholder')
    else:
        print('ERROR: Cannot find logo placeholder!')
        new_html = html

# Write back
with open(r'd:\DU-AN-CAMERA\slides.html', 'w', encoding='utf-8') as f:
    f.write(new_html)

print(f'New file: {len(new_html):,} chars')
print(f'Logo base64 length: {len(logo_b64)} chars')
print('DONE')
