//! The app is a window onto the hosted Nowcast: the server does the weather work and keeps
//! everyone's places, so the app stays tiny and gets every change the moment it's deployed.

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("nowcast failed to start");
}
