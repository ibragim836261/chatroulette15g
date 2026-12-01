import os, secrets, time
from flask import Flask, render_template, request, session, redirect, url_for
from flask_socketio import SocketIO, join_room, leave_room, emit

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', secrets.token_hex(32))
socketio = SocketIO(app, cors_allowed_origins=[])
ACCESS_CODE = os.environ.get('ACCESS_CODE', '')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', '')
rooms = {}  # room_id -> {members: set(sid), created: timestamp}
reports = []

@app.route('/', methods=['GET','POST'])
def index():
    if request.method == 'POST':
        code = request.form.get('code','')
        if ACCESS_CODE and secrets.compare_digest(code, ACCESS_CODE):
            session['access'] = True
            return redirect(url_for('index'))
        return render_template('index.html', error='Неверный код доступа')
    if not session.get('access'):
        return render_template('index.html')
    return render_template('index.html', unlocked=True)

@app.route('/moderator', methods=['GET','POST'])
def moderator():
    if request.method == 'POST':
        password = request.form.get('password','')
        if ADMIN_PASSWORD and secrets.compare_digest(password, ADMIN_PASSWORD):
            session['moderator'] = True
            return redirect(url_for('moderator'))
        return render_template('index.html', moderator_login=True, error='Неверный пароль')
    if not session.get('moderator'):
        return render_template('index.html', moderator_login=True)
    return render_template('index.html', moderator=True, rooms_view=[{'id':k,'count':len(v['members']),'age':int(time.time()-v['created'])} for k,v in rooms.items()], reports=reports[-100:])

@app.route('/logout')
def logout():
    session.clear(); return redirect(url_for('index'))

@socketio.on('connect')
def on_connect():
    if not session.get('access'):
        return False

@socketio.on('join_room')
def on_join(data):
    if not session.get('access'): return
    rid = str(data.get('room','')).strip().upper()
    if not (4 <= len(rid) <= 12):
        emit('notice', {'text':'Код комнаты должен быть от 4 до 12 символов.'}); return
    room = rooms.setdefault(rid, {'members':set(), 'created':time.time()})
    if len(room['members']) >= 2 and request.sid not in room['members']:
        emit('notice', {'text':'Комната уже заполнена (2 участника).'}); return
    room['members'].add(request.sid); join_room(rid)
    emit('joined', {'room':rid, 'count':len(room['members'])})
    emit('peer_joined', {'sid':request.sid}, room=rid, include_self=False)
    emit('room_count', {'count':len(room['members'])}, room=rid)

@socketio.on('signal')
def on_signal(data):
    if not session.get('access'): return
    rid = str(data.get('room','')).strip().upper()
    if rid not in rooms or request.sid not in rooms[rid]['members']: return
    emit('signal', data.get('payload'), room=rid, include_self=False)

@socketio.on('leave_room')
def on_leave(data):
    rid = str(data.get('room','')).strip().upper()
    _leave(rid, request.sid)

@socketio.on('report')
def on_report(data):
    if not session.get('access'): return
    rid = str(data.get('room','')).strip().upper()[:12]
    reason = str(data.get('reason',''))[:300]
    reports.append({'room':rid, 'reason':reason, 'time':time.strftime('%Y-%m-%d %H:%M:%S')})
    emit('notice', {'text':'Жалоба отправлена модераторам.'})

@socketio.on('disconnect')
def on_disconnect():
    for rid in list(rooms):
        if request.sid in rooms[rid]['members']:
            _leave(rid, request.sid)

def _leave(rid, sid):
    if rid in rooms:
        rooms[rid]['members'].discard(sid)
        leave_room(rid)
        emit('peer_left', {}, room=rid)
        emit('room_count', {'count':len(rooms[rid]['members'])}, room=rid)
        if not rooms[rid]['members']:
            del rooms[rid]

if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=int(os.environ.get('PORT',5000)))
