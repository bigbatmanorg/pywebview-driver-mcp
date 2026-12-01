import webview
webview.create_window('First fixture',html='<html><head><title>First fixture</title></head><body><button>First</button></body></html>')
webview.create_window('Second fixture',html='<html><head><title>Second fixture</title></head><body><button>Second</button></body></html>')
webview.start(gui='qt')
