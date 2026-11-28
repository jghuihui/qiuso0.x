"""验证 QIUOS 多用户隔离与 OOBE 软件预装（真实浏览器）"""
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8777/index.html"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(BASE, wait_until="domcontentloaded")
    page.wait_for_timeout(1500)

    # 1) Users 模块是否加载
    ok_users = page.evaluate("typeof Users !== 'undefined'")
    print("[1] Users 模块加载:", ok_users)

    # 2) 模拟 OOBE 完成的初始状态：创建两个用户，各自不同数据
    page.evaluate("""() => {
        localStorage.clear();
        // 用户 A
        Users.create({name:'辉辉', email:'hui@qiu.dev', pin:'1111', snapshot:{
            SETTINGS:{userName:'辉辉', theme:'dark', pin:'1111', accentColor:'#38bdf8'},
            SESSION:{isLoggedIn:false}, FS:{root:{id:'root',name:'A的文件',type:'folder',children:[]}},
            DESKTOP_LAYOUT:{icons:[{id:'files',x:0,y:0}]}, APP_USAGE:{}, NOTIFICATIONS:[]
        }, setActive:true});
        // 用户 B
        Users.create({name:'测试用户', email:'test@qiu.dev', pin:'2222', snapshot:{
            SETTINGS:{userName:'测试用户', theme:'light', pin:'2222', accentColor:'#f43f5e'},
            SESSION:{isLoggedIn:false}, FS:{root:{id:'root',name:'B的文件',type:'folder',children:[]}},
            DESKTOP_LAYOUT:{icons:[{id:'settings',x:0,y:0}]}, APP_USAGE:{}, NOTIFICATIONS:[]
        }});
    }""")
    us = page.evaluate("Users.list().map(u=>({name:u.name,pin:u.pin}))")
    print("[2] 账户列表:", us)

    # 3) PIN 校验隔离
    v1 = page.evaluate("Users.verifyPin(Users.list()[0].id,'1111')")
    v2 = page.evaluate("Users.verifyPin(Users.list()[0].id,'2222')")
    print("[3] PIN 校验 A(1111)=%s A(2222)=%s" % (v1, v2))

    # 4) 切换用户后数据快照隔离（不 reload，直接检查 restore 结果）
    b_id = page.evaluate("Users.list()[1].id")
    page.evaluate("(uid)=>Users.switchTo(uid,{autoLogin:false,reload:false})", b_id)
    page.wait_for_timeout(300)
    fs_name = page.evaluate("JSON.parse(localStorage.getItem('fluentos.fs')).root.name")
    theme = page.evaluate("JSON.parse(localStorage.getItem('fluentos.settings')).theme")
    print("[4] 切换到B后: 文件系统='%s' 主题='%s'" % (fs_name, theme))

    # 5) OOBE 预装 UI
    page.evaluate("localStorage.clear(); location.reload()")
    page.wait_for_timeout(1500)
    # 强制显示 OOBE 最后一步
    page.evaluate("OOBE.show(); OOBE._setStep(6)")
    page.wait_for_timeout(800)
    app_items = page.locator(".oobe-app-item").count()
    print("[5] OOBE 预装软件项数:", app_items)
    page.screenshot(path="/workspace/QIUOS/docs/multiusers-oobe-verified.png")

    # 6) 登录界面用户选择器
    page.evaluate("localStorage.clear(); location.reload()")
    page.wait_for_timeout(1200)
    page.evaluate("""() => {
        Users.create({name:'辉辉',pin:'1111',setActive:true});
        Users.create({name:'测试用户',pin:'2222'});
        OOBE._markCompleted();
        State.setView('login');
    }""")
    page.wait_for_timeout(500)
    # 点击切换用户
    try:
        page.click("#login-switch-user", timeout=2000)
        page.wait_for_timeout(400)
        picker_visible = page.locator("#qiu-user-picker").is_visible()
        picker_items = page.locator(".qiu-user-picker-item").count()
        print("[6] 用户选择器可见=%s 账户项=%d" % (picker_visible, picker_items))
        page.screenshot(path="/workspace/QIUOS/docs/multiusers-login-verified.png")
    except Exception as e:
        print("[6] 选择器测试失败:", str(e)[:80])

    print("[7] JS 错误:", errs if errs else "无")
    browser.close()
