import requests
from bs4 import BeautifulSoup

URL = 'https://josetechmanage.vercel.app/'
USERNAME = 'admin'
PASSWORD = 'Admin@1234'

s = requests.Session()
resp = s.get(URL, timeout=30)
print('GET status', resp.status_code)

# try get csrf token from cookie
csrftoken = s.cookies.get('csrftoken')
if not csrftoken:
    # try to parse from form
    soup = BeautifulSoup(resp.text, 'html.parser')
    token_input = soup.find('input', attrs={'name': 'csrfmiddlewaretoken'})
    if token_input:
        csrftoken = token_input.get('value')
print('CSRF token:', csrftoken)

data = {'username': USERNAME, 'password': PASSWORD, 'csrfmiddlewaretoken': csrftoken}
headers = {'Referer': URL}
post = s.post(URL, data=data, headers=headers, timeout=30)
print('POST status', post.status_code)

text = post.text
init_msg = 'The application is still initializing. Please try again in a moment.'
invalid_msg = 'Invalid credentials. Please sign in with your username and password.'
print('initializing present:', init_msg in text)
print('invalid present:', invalid_msg in text)
if init_msg in text:
    i = text.find(init_msg)
    print(text[i-200:i+200])
if invalid_msg in text:
    i = text.find(invalid_msg)
    print(text[i-200:i+200])
