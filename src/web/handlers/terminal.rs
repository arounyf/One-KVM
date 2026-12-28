use axum::{
    extract::{
        ws::{Message, WebSocket, WebSocketUpgrade},
        State,
    },
    response::Response,
    Extension, Json,
};
use futures::{SinkExt, StreamExt};
use serde_json::{json, Value};
use std::sync::Arc;

use crate::error::AppError;
use crate::state::AppState;

#[cfg(unix)]
use std::{
    collections::VecDeque,
    fs::File,
    io,
    os::fd::{AsRawFd, FromRawFd, OwnedFd},
    path::Path,
    process::Stdio,
    sync::{
        atomic::{AtomicBool, AtomicI32, Ordering},
        Mutex as StdMutex, OnceLock,
    },
    time::Duration,
};
#[cfg(unix)]
use tokio::{io::unix::AsyncFd, sync::broadcast};

#[cfg(unix)]
const TERMINAL_SCROLLBACK_MAX_BYTES: usize = 128 * 1024;
#[cfg(unix)]
const TERMINAL_EXIT_UNSET: i32 = i32::MIN;

pub async fn terminal_ws(
    Extension(auth): Extension<crate::auth::Session>,
    State(state): State<Arc<AppState>>,
    ws: WebSocketUpgrade,
) -> Response {
    ws.on_upgrade(move |socket| async move {
        auth.run_until_ended(handle_terminal_websocket(socket, state))
            .await
    })
}

#[cfg(unix)]
fn terminal_command(shell: &str) -> Vec<String> {
    let shell = if shell.trim().is_empty() {
        "/bin/login".to_string()
    } else {
        shell.trim().to_string()
    };
    vec![shell]
}

#[cfg(unix)]
fn read_pty(fd: &OwnedFd, buf: &mut [u8]) -> io::Result<usize> {
    let n = unsafe {
        libc::read(
            fd.as_raw_fd(),
            buf.as_mut_ptr() as *mut libc::c_void,
            buf.len(),
        )
    };
    if n > 0 {
        Ok(n as usize)
    } else if n == 0 {
        Err(io::Error::new(io::ErrorKind::UnexpectedEof, "pty closed"))
    } else {
        Err(io::Error::last_os_error())
    }
}

#[cfg(unix)]
fn write_pty(fd: &OwnedFd, data: &[u8]) -> io::Result<usize> {
    let n = unsafe {
        libc::write(
            fd.as_raw_fd(),
            data.as_ptr() as *const libc::c_void,
            data.len(),
        )
    };
    if n >= 0 {
        Ok(n as usize)
    } else {
        Err(io::Error::last_os_error())
    }
}

#[cfg(unix)]
fn resize_pty(fd: &OwnedFd, cols: u16, rows: u16) {
    let ws = libc::winsize {
        ws_row: rows.max(1),
        ws_col: cols.max(1),
        ws_xpixel: 0,
        ws_ypixel: 0,
    };
    unsafe {
        libc::ioctl(fd.as_raw_fd(), libc::TIOCSWINSZ as _, &ws);
    }
}

#[cfg(unix)]
async fn write_all_pty(fd: &AsyncFd<OwnedFd>, data: &[u8]) -> io::Result<()> {
    let mut offset = 0;
    while offset < data.len() {
        let mut guard = fd.writable().await?;
        match guard.try_io(|inner| write_pty(inner.get_ref(), &data[offset..])) {
            Ok(Ok(0)) => {
                return Err(io::Error::new(
                    io::ErrorKind::WriteZero,
                    "PTY write returned zero",
                ))
            }
            Ok(Ok(written)) => offset += written,
            Ok(Err(error)) => return Err(error),
            Err(_would_block) => continue,
        }
    }
    Ok(())
}

#[cfg(unix)]
fn spawn_pty(command: &[String]) -> Result<(AsyncFd<OwnedFd>, tokio::process::Child), String> {
    if command.is_empty() {
        return Err("empty terminal command".to_string());
    }
    let mut master: libc::c_int = -1;
    let mut slave: libc::c_int = -1;
    let default_size = libc::winsize {
        ws_row: 24,
        ws_col: 80,
        ws_xpixel: 0,
        ws_ypixel: 0,
    };
    let rc = unsafe {
        libc::openpty(
            &mut master,
            &mut slave,
            std::ptr::null_mut(),
            std::ptr::null(),
            &default_size,
        )
    };
    if rc != 0 {
        return Err(format!(
            "openpty failed: {}",
            io::Error::last_os_error()
        ));
    }
    unsafe {
        libc::fcntl(master, libc::F_SETFD, libc::FD_CLOEXEC);
        let flags = libc::fcntl(master, libc::F_GETFL);
        if flags >= 0 {
            libc::fcntl(master, libc::F_SETFL, flags | libc::O_NONBLOCK);
        }
    }

    let slave_file = unsafe { File::from_raw_fd(slave) };
    let stdin = match slave_file.try_clone() {
        Ok(file) => Stdio::from(file),
        Err(error) => {
            unsafe {
                libc::close(master);
            }
            return Err(format!("cannot duplicate PTY slave: {error}"));
        }
    };
    let stdout = match slave_file.try_clone() {
        Ok(file) => Stdio::from(file),
        Err(error) => {
            unsafe {
                libc::close(master);
            }
            return Err(format!("cannot duplicate PTY slave: {error}"));
        }
    };
    let stderr = Stdio::from(slave_file);

    let mut process = tokio::process::Command::new(&command[0]);
    process
        .args(&command[1..])
        .stdin(stdin)
        .stdout(stdout)
        .stderr(stderr)
        .env("TERM", "xterm-256color")
        .env("COLORTERM", "truecolor")
        .kill_on_drop(true);
    if let Ok(home) = std::env::var("HOME") {
        if Path::new(&home).is_dir() {
            process.current_dir(home);
        }
    }
    unsafe {
        process.pre_exec(|| {
            if libc::setsid() < 0 {
                return Err(io::Error::last_os_error());
            }
            if libc::ioctl(0, libc::TIOCSCTTY as _, 0) < 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(())
        });
    }
    let child = match process.spawn() {
        Ok(child) => child,
        Err(error) => {
            unsafe {
                libc::close(master);
            }
            return Err(format!("cannot start terminal process: {error}"));
        }
    };
    let master = unsafe { OwnedFd::from_raw_fd(master) };
    let async_fd = AsyncFd::new(master).map_err(|error| format!("cannot register PTY: {error}"))?;
    Ok((async_fd, child))
}

#[cfg(unix)]
#[derive(Clone)]
enum SessionEvent {
    Output(Vec<u8>),
    Exit(Option<i32>),
}

#[cfg(unix)]
struct PersistentSession {
    pty: Arc<AsyncFd<OwnedFd>>,
    tx: broadcast::Sender<SessionEvent>,
    scrollback: StdMutex<VecDeque<u8>>,
    write_lock: tokio::sync::Mutex<()>,
    alive: AtomicBool,
    exit_code: AtomicI32,
    pid: i32,
}

#[cfg(unix)]
impl PersistentSession {
    fn is_alive(&self) -> bool {
        self.alive.load(Ordering::Acquire)
    }

    fn exit_code(&self) -> Option<i32> {
        let code = self.exit_code.load(Ordering::Acquire);
        if code == TERMINAL_EXIT_UNSET {
            None
        } else {
            Some(code)
        }
    }

    /// Append PTY output and notify attached clients under the same lock that
    /// `attach_snapshot` uses, so a new client cannot see a chunk twice.
    fn publish_output(&self, chunk: &[u8]) {
        let mut scrollback = self
            .scrollback
            .lock()
            .unwrap_or_else(|error| error.into_inner());
        scrollback.extend(chunk);
        if scrollback.len() > TERMINAL_SCROLLBACK_MAX_BYTES {
            let excess = scrollback.len() - TERMINAL_SCROLLBACK_MAX_BYTES;
            scrollback.drain(..excess);
        }
        let _ = self.tx.send(SessionEvent::Output(chunk.to_vec()));
    }

    fn attach_snapshot(&self) -> (broadcast::Receiver<SessionEvent>, Vec<u8>) {
        let scrollback = self
            .scrollback
            .lock()
            .unwrap_or_else(|error| error.into_inner());
        let rx = self.tx.subscribe();
        (rx, scrollback.iter().copied().collect())
    }

    fn mark_exited(&self, code: Option<i32>) {
        if !self.alive.swap(false, Ordering::AcqRel) {
            return;
        }
        self.exit_code
            .store(code.unwrap_or(TERMINAL_EXIT_UNSET), Ordering::Release);
        let _ = self.tx.send(SessionEvent::Exit(code));
        clear_persistent_session_if_same(self);
    }
}

#[cfg(unix)]
fn persistent_session_slot() -> &'static StdMutex<Option<Arc<PersistentSession>>> {
    static SLOT: OnceLock<StdMutex<Option<Arc<PersistentSession>>>> = OnceLock::new();
    SLOT.get_or_init(|| StdMutex::new(None))
}

#[cfg(unix)]
fn clear_persistent_session_if_same(session: &PersistentSession) {
    let mut guard = persistent_session_slot()
        .lock()
        .unwrap_or_else(|error| error.into_inner());
    let matches = guard
        .as_ref()
        .is_some_and(|current| std::ptr::eq(Arc::as_ptr(current), session));
    if matches {
        *guard = None;
    }
}

#[cfg(unix)]
fn get_or_create_persistent_session(shell: &str) -> Result<Arc<PersistentSession>, String> {
    let mut guard = persistent_session_slot()
        .lock()
        .unwrap_or_else(|error| error.into_inner());
    if let Some(session) = guard.as_ref() {
        if session.is_alive() {
            return Ok(session.clone());
        }
    }

    let command = terminal_command(shell);
    let (pty, child) = spawn_pty(&command)?;
    let pid = child.id().map(|id| id as i32).unwrap_or(-1);
    let pty = Arc::new(pty);
    let (tx, _) = broadcast::channel(512);
    let session = Arc::new(PersistentSession {
        pty: pty.clone(),
        tx,
        scrollback: StdMutex::new(VecDeque::new()),
        write_lock: tokio::sync::Mutex::new(()),
        alive: AtomicBool::new(true),
        exit_code: AtomicI32::new(TERMINAL_EXIT_UNSET),
        pid,
    });
    *guard = Some(session.clone());
    drop(guard);

    spawn_session_reader(session.clone(), child, pty);
    Ok(session)
}

#[cfg(unix)]
fn spawn_session_reader(
    session: Arc<PersistentSession>,
    mut child: tokio::process::Child,
    pty: Arc<AsyncFd<OwnedFd>>,
) {
    tokio::spawn(async move {
        let mut waited = false;
        let mut code = None;
        loop {
            tokio::select! {
                readable = pty.readable() => {
                    match readable {
                        Ok(mut guard) => {
                            let result = guard.try_io(|inner| {
                                let mut chunk = vec![0u8; 8192];
                                let n = read_pty(inner.get_ref(), &mut chunk)?;
                                chunk.truncate(n);
                                Ok(chunk)
                            });
                            match result {
                                Ok(Ok(chunk)) => {
                                    drop(guard);
                                    session.publish_output(&chunk);
                                }
                                Ok(Err(error)) => {
                                    drop(guard);
                                    if error.kind() != io::ErrorKind::WouldBlock {
                                        break;
                                    }
                                }
                                Err(_would_block) => continue,
                            }
                        }
                        Err(_) => break,
                    }
                }
                status = child.wait() => {
                    waited = true;
                    code = status.ok().and_then(|status| status.code());
                    break;
                }
            }
        }
        if !waited {
            match tokio::time::timeout(Duration::from_millis(500), child.wait()).await {
                Ok(Ok(status)) => code = status.code(),
                _ => {
                    let _ = child.start_kill();
                }
            }
        }
        session.mark_exited(code);
    });
}

/// Kill the built-in persistent terminal session (used by reset and when the
/// related extension settings change).
pub(crate) fn reset_persistent_terminal() {
    #[cfg(unix)]
    {
        let taken = persistent_session_slot()
            .lock()
            .unwrap_or_else(|error| error.into_inner())
            .take();
        if let Some(session) = taken {
            if session.alive.swap(false, Ordering::AcqRel) {
                let _ = session.tx.send(SessionEvent::Exit(None));
            }
            if session.pid > 0 {
                unsafe {
                    libc::kill(-session.pid, libc::SIGKILL);
                }
            }
        }
    }
}

#[cfg(unix)]
async fn reject_websocket(socket: WebSocket, message: &str) {
    let (mut sender, _receiver) = socket.split();
    let _ = sender
        .send(Message::Text(
            json!({"type":"error","message":message}).to_string().into(),
        ))
        .await;
    let _ = sender.send(Message::Close(None)).await;
}

#[cfg(unix)]
async fn write_session_input(session: &PersistentSession, data: &[u8]) -> io::Result<()> {
    let _guard = session.write_lock.lock().await;
    write_all_pty(&session.pty, data).await
}

#[cfg(unix)]
async fn handle_persistent_websocket(socket: WebSocket, session: Arc<PersistentSession>) {
    let (mut ws_tx, mut ws_rx) = socket.split();
    let (mut rx, snapshot) = session.attach_snapshot();
    if !snapshot.is_empty()
        && ws_tx
            .send(Message::Binary(snapshot.into()))
            .await
            .is_err()
    {
        return;
    }
    if !session.is_alive() {
        let _ = ws_tx
            .send(Message::Text(
                json!({"type":"exit","code":session.exit_code()})
                    .to_string()
                    .into(),
            ))
            .await;
        let _ = ws_tx.send(Message::Close(None)).await;
        return;
    }
    loop {
        tokio::select! {
            event = rx.recv() => {
                match event {
                    Ok(SessionEvent::Output(chunk)) => {
                        if ws_tx.send(Message::Binary(chunk.into())).await.is_err() {
                            break;
                        }
                    }
                    Ok(SessionEvent::Exit(code)) => {
                        let _ = ws_tx.send(Message::Text(
                            json!({"type":"exit","code":code}).to_string().into()
                        )).await;
                        break;
                    }
                    Err(broadcast::error::RecvError::Lagged(_)) => continue,
                    Err(broadcast::error::RecvError::Closed) => break,
                }
            }
            message = ws_rx.next() => {
                match message {
                    Some(Ok(Message::Binary(data))) => {
                        if let Err(error) = write_session_input(&session, &data).await {
                            tracing::debug!("Terminal input write failed: {error}");
                            break;
                        }
                    }
                    Some(Ok(Message::Text(text))) => {
                        if let Ok(value) = serde_json::from_str::<Value>(&text) {
                            match value.get("type").and_then(Value::as_str) {
                                Some("resize") => {
                                    let cols = value.get("cols").and_then(Value::as_u64).unwrap_or(80).clamp(1, 1000) as u16;
                                    let rows = value.get("rows").and_then(Value::as_u64).unwrap_or(24).clamp(1, 1000) as u16;
                                    resize_pty(session.pty.get_ref(), cols, rows);
                                }
                                Some("input") => {
                                    if let Some(data) = value.get("data").and_then(Value::as_str) {
                                        if let Err(error) = write_session_input(&session, data.as_bytes()).await {
                                            tracing::debug!("Terminal input write failed: {error}");
                                            break;
                                        }
                                    }
                                }
                                _ => {}
                            }
                        }
                    }
                    Some(Ok(Message::Ping(data))) => {
                        let _ = ws_tx.send(Message::Pong(data)).await;
                    }
                    Some(Ok(Message::Close(_))) | None => break,
                    Some(Ok(_)) => {}
                    Some(Err(_)) => break,
                }
            }
        }
    }
    let _ = ws_tx.send(Message::Close(None)).await;
}

#[cfg(unix)]
async fn handle_direct_websocket(
    socket: WebSocket,
    pty: AsyncFd<OwnedFd>,
    mut child: tokio::process::Child,
) {
    let (mut ws_tx, mut ws_rx) = socket.split();
    loop {
        tokio::select! {
            readable = pty.readable() => {
                match readable {
                    Ok(mut guard) => {
                        match guard.try_io(|inner| {
                            let mut chunk = vec![0u8; 8192];
                            let n = read_pty(inner.get_ref(), &mut chunk)?;
                            chunk.truncate(n);
                            Ok(chunk)
                        }) {
                            Ok(Ok(chunk)) => {
                                drop(guard);
                                if ws_tx.send(Message::Binary(chunk.into())).await.is_err() {
                                    break;
                                }
                            }
                            Ok(Err(error)) => {
                                drop(guard);
                                if error.kind() != io::ErrorKind::WouldBlock {
                                    let _ = ws_tx.send(Message::Text(
                                        json!({"type":"exit","reason":error.to_string()}).to_string().into()
                                    )).await;
                                    break;
                                }
                            }
                            Err(_would_block) => continue,
                        }
                    }
                    Err(_) => break,
                }
            }
            message = ws_rx.next() => {
                match message {
                    Some(Ok(Message::Binary(data))) => {
                        if let Err(error) = write_all_pty(&pty, &data).await {
                            tracing::debug!("Terminal input write failed: {error}");
                            break;
                        }
                    }
                    Some(Ok(Message::Text(text))) => {
                        if let Ok(value) = serde_json::from_str::<Value>(&text) {
                            match value.get("type").and_then(Value::as_str) {
                                Some("resize") => {
                                    let cols = value.get("cols").and_then(Value::as_u64).unwrap_or(80).clamp(1, 1000) as u16;
                                    let rows = value.get("rows").and_then(Value::as_u64).unwrap_or(24).clamp(1, 1000) as u16;
                                    resize_pty(pty.get_ref(), cols, rows);
                                }
                                Some("input") => {
                                    if let Some(data) = value.get("data").and_then(Value::as_str) {
                                        if let Err(error) = write_all_pty(&pty, data.as_bytes()).await {
                                            tracing::debug!("Terminal input write failed: {error}");
                                            break;
                                        }
                                    }
                                }
                                _ => {}
                            }
                        }
                    }
                    Some(Ok(Message::Ping(data))) => {
                        let _ = ws_tx.send(Message::Pong(data)).await;
                    }
                    Some(Ok(Message::Close(_))) | None => break,
                    Some(Ok(_)) => {}
                    Some(Err(_)) => break,
                }
            }
            status = child.wait() => {
                let code = status.ok().and_then(|status| status.code());
                let _ = ws_tx.send(Message::Text(
                    json!({"type":"exit","code":code}).to_string().into()
                )).await;
                break;
            }
        }
    }
    let _ = ws_tx.send(Message::Close(None)).await;
}

#[cfg(unix)]
async fn handle_terminal_websocket(socket: WebSocket, state: Arc<AppState>) {
    let config = state.config.get();
    if !config.extensions.ttyd.enabled {
        reject_websocket(socket, "web terminal is disabled").await;
        return;
    }
    let shell = config.extensions.ttyd.shell.clone();
    if config.extensions.ttyd.use_tmux {
        let session = match get_or_create_persistent_session(&shell) {
            Ok(session) => session,
            Err(error) => {
                tracing::error!("Failed to start built-in web terminal: {error}");
                reject_websocket(socket, &error).await;
                return;
            }
        };
        handle_persistent_websocket(socket, session).await;
        return;
    }
    let command = terminal_command(&shell);
    let (pty, child) = match spawn_pty(&command) {
        Ok(value) => value,
        Err(error) => {
            tracing::error!("Failed to start built-in web terminal: {error}");
            reject_websocket(socket, &error).await;
            return;
        }
    };
    handle_direct_websocket(socket, pty, child).await;
}

#[cfg(not(unix))]
async fn handle_terminal_websocket(mut socket: WebSocket, _state: Arc<AppState>) {
    let _ = socket
        .send(Message::Text(
            json!({"type":"error","message":"built-in web terminal is not supported on this platform"})
                .to_string()
                .into(),
        ))
        .await;
    let _ = socket.send(Message::Close(None)).await;
}

pub async fn terminal_reset() -> Result<Json<Value>, AppError> {
    reset_persistent_terminal();
    Ok(Json(json!({ "success": true })))
}
