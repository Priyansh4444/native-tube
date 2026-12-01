//! Record and replay HTTP answers, so benchmarks see the same data at the same
//! speed on every run and in every frontend.
//!
//! `NT_FIXTURES=<dir>` turns it on. `NT_FIXTURE_MODE=record` fetches from the
//! network and saves every answer; `replay` (the default when the directory is
//! set) answers only from the directory and fails on anything unrecorded;
//! `auto` replays what it has and records the rest.
//! `NT_FIXTURE_DELAY_MS` adds the same response delay to each replayed hit.

use crate::error::{Error, Result};
use std::path::PathBuf;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    Record,
    Replay,
    Auto,
}

#[derive(Clone, Debug)]
pub struct Fixtures {
    dir: PathBuf,
    mode: Mode,
    delay: std::time::Duration,
    /// Every key asked for, so tests can check which requests a call makes.
    #[cfg(test)]
    pub(crate) asked: std::sync::Arc<std::sync::Mutex<Vec<String>>>,
}

impl Fixtures {
    pub fn from_env() -> Option<Fixtures> {
        let dir = PathBuf::from(std::env::var_os("NT_FIXTURES")?);
        let mode = match std::env::var("NT_FIXTURE_MODE").as_deref() {
            Ok("record") => Mode::Record,
            Ok("auto") => Mode::Auto,
            _ => Mode::Replay,
        };
        let _ = std::fs::create_dir_all(&dir);
        let mut fixtures = Fixtures::new(dir, mode);
        if mode == Mode::Replay
            && let Some(ms) = std::env::var("NT_FIXTURE_DELAY_MS")
                .ok()
                .and_then(|value| value.parse().ok())
        {
            fixtures.delay = std::time::Duration::from_millis(ms);
        }
        Some(fixtures)
    }

    pub(crate) fn new(dir: PathBuf, mode: Mode) -> Fixtures {
        Fixtures {
            dir,
            mode,
            delay: std::time::Duration::ZERO,
            #[cfg(test)]
            asked: Default::default(),
        }
    }

    fn path(&self, key: &str) -> PathBuf {
        self.dir.join(format!("{:016x}.bin", fnv1a(key.as_bytes())))
    }

    /// `Ok(None)` means "go to the network".
    pub async fn lookup(&self, key: &str) -> Result<Option<bytes::Bytes>> {
        #[cfg(test)]
        self.asked
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .push(key.to_string());
        if self.mode == Mode::Record {
            return Ok(None);
        }
        match std::fs::read(self.path(key)) {
            Ok(b) => {
                if !self.delay.is_zero() {
                    tokio::time::sleep(self.delay).await;
                }
                Ok(Some(b.into()))
            }
            Err(_) if self.mode == Mode::Auto => Ok(None),
            Err(_) => Err(Error::Fixture(key.chars().take(160).collect())),
        }
    }

    pub fn store(&self, key: &str, body: &[u8]) {
        if self.mode == Mode::Replay {
            return;
        }
        let path = self.path(key);
        let tmp = path.with_extension("tmp");
        if std::fs::write(&tmp, body).is_ok() {
            let _ = std::fs::rename(&tmp, &path);
        }
        // An index makes the directory auditable by hand.
        use std::io::Write;
        if let Ok(mut f) = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(self.dir.join("index.txt"))
        {
            let _ = writeln!(
                f,
                "{:016x} {}",
                fnv1a(key.as_bytes()),
                key.chars().take(200).collect::<String>()
            );
        }
    }
}

fn fnv1a(bytes: &[u8]) -> u64 {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for b in bytes {
        h ^= u64::from(*b);
        h = h.wrapping_mul(0x0100_0000_01b3);
    }
    h
}
