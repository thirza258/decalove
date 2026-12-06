package com.decalove.app.core.network

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

/**
 * Server addresses are user-visible in debug builds and must be treated as input, not
 * configuration: normalise them, reject credentials/query/fragment, and resolve every
 * asset through the same base so an image URL can never point somewhere else.
 */
object ServerUrl {
    fun normalize(raw: String): String? {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return null
        val withScheme = when {
            trimmed.startsWith("https://", ignoreCase = true) -> trimmed
            trimmed.startsWith("http://", ignoreCase = true) -> trimmed
            else -> "https://$trimmed"
        }
        val parsed = withScheme.toHttpUrlOrNull() ?: return null
        if (parsed.username.isNotEmpty() || parsed.password.isNotEmpty()) return null
        if (parsed.query != null || parsed.fragment != null) return null

        var path = parsed.encodedPath
        if (path.isEmpty() || path == "/") path = "/api/v1/"
        if (!path.endsWith('/')) path += "/"
        return parsed.newBuilder()
            .encodedPath(path)
            .query(null)
            .fragment(null)
            .build()
            .toString()
    }

    /** Resolve a server-relative path against the configured `/api/v1/` base. */
    fun resolve(baseUrl: String, path: String?): String? {
        val value = path?.trim().orEmpty()
        if (value.isEmpty()) return null
        val parsed = value.toHttpUrlOrNull()
        if (parsed != null) {
            return if (parsed.scheme == "http" || parsed.scheme == "https") value else null
        }
        // Anything carrying a scheme that did not parse as HTTP(S) is not a path.
        if (value.contains("://")) return null
        val base = baseUrl.toHttpUrlOrNull() ?: return null
        if (value.startsWith('/')) {
            // The API's own proxy URLs are root-relative and already carry /api/v1/.
            return base.newBuilder().encodedPath(value).query(null).build().toString()
        }
        return base.newBuilder().addPathSegments(value).build().toString()
    }

    fun origin(baseUrl: String): String? {
        val base = baseUrl.toHttpUrlOrNull() ?: return null
        return "${base.scheme}://${base.host}" + (if (base.port != 80 && base.port != 443) ":${base.port}" else "")
    }
}