# Clopper-Pearson thresholds from R's own qbeta (independent of Panel-MIC, SciPy and the page).
# within: largest x = A + M with exact upper limit qbeta(1 - a, x + 1, n - x) <= 1 - p (-1 if none)
# above: smallest x = A with exact lower limit qbeta(a, x, n - x + 1) > 1 - p (n + 1 if none)
args <- commandArgs(TRUE); nmax <- as.integer(args[1]); out <- args[2]
rows <- list()
for (p in c(0.9, 0.95, 0.99)) for (a in c(0.025, 0.05)) {
  w <- integer(nmax); b <- integer(nmax)
  for (n in 1:nmax) {
    lo <- 0L; hi <- n - 1L; best <- -1L
    while (lo <= hi) { m <- (lo + hi) %/% 2L
      if (qbeta(1 - a, m + 1, n - m) <= 1 - p) { best <- m; lo <- m + 1L } else hi <- m - 1L }
    w[n] <- best
    lo <- 1L; hi <- n; best <- n + 1L
    while (lo <= hi) { m <- (lo + hi) %/% 2L
      if (qbeta(a, m, n - m + 1) > 1 - p) { best <- m; hi <- m - 1L } else lo <- m + 1L }
    b[n] <- best
  }
  rows[[length(rows) + 1]] <- data.frame(p = p, alpha = a, n = 1:nmax, within = w, above = b)
}
write.csv(do.call(rbind, rows), out, row.names = FALSE)
cat(R.version.string, "\n")
