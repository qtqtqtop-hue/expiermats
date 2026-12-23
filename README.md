# مخزن الصلاحية - شركة الريان

## ١. الرفع إلى GitHub (خاص)
أنشئ من https://github.com/new مستودعاً باسم `alrayan-inventory` واختر **Private**، دون إضافة README. ثم من داخل هذا المجلد:

    git init -b main
    git add .
    git status          # تأكد أنه لا يوجد أي ملف db أو secret_key
    git commit -m "Flask inventory"
    git remote add origin https://github.com/USERNAME/alrayan-inventory.git
    git push -u origin main

لا ترفع الملفات بالسحب في موقع GitHub، لأن هذه الطريقة تتجاهل `.gitignore`.

## ٢. النشر على PythonAnywhere
خذ أولاً نسخة احتياطية من `inventory.db`. افتح Bash console:

    git clone https://github.com/USERNAME/alrayan-inventory.git
    cd alrayan-inventory
    python3.13 -m venv .venv
    .venv/bin/pip install -r requirements.txt

(للمستودع الخاص يطلب git اسم المستخدم و Personal access token بدل كلمة السر: GitHub ← Settings ← Developer settings ← Fine-grained token، لهذا المستودع فقط وبصلاحية Contents: Read-only.)

من تبويب **Files** ارفع `inventory.db` الحالية إلى مجلد `alrayan-inventory`. ثم:

    .venv/bin/flask --app app set-password admin

من تبويب **Web**: Add a new web app ← Manual configuration ← نفس إصدار Python (3.13)، ثم:
- Source code: `/home/PAUSER/alrayan-inventory`
- Virtualenv: `/home/PAUSER/alrayan-inventory/.venv`
- ملف WSGI: امسح محتواه وضع:

        import sys
        sys.path.insert(0, "/home/PAUSER/alrayan-inventory")
        from app import app as application

- فعّل **Force HTTPS** ثم اضغط **Reload**.

## التحديث لاحقاً
`git pull` ثم Reload. بياناتك لا تتأثر.

## للتجربة على جهازك
    pip install -r requirements.txt
    flask --app app set-password admin
    LOCAL_HTTP=1 flask --app app run
(في PowerShell: `$env:LOCAL_HTTP=1` ثم `flask --app app run`)
