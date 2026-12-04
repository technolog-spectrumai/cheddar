//! Cheddar: Cedar's policies for robotics, the site rules a robot swarm works under. The twin of the Python package
//! (`python/cheddar`); both answer `tests/cases.json` the same. See README.md for the syntax.
pub mod expr;
pub mod flat;
pub mod policy;
pub mod sha;

pub use expr::{Entities, EvalError, Uid};
pub use flat::{from_flat, load};
pub use policy::{problems, Decision, Request, Rules, FORMAT};
