package com.decalove.app.core.network

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Interceptor
import okhttp3.Response
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Rewrites Retrofit's placeholder host onto the configured server.
 *
 * Retrofit needs a base URL at construction; the player may change it later. Keeping the
 * paths relative and rewriting here means a settings change is one volatile read away.
 * `/health` lives at the origin root, outside the `/api/v1/` prefix.
 */
@Singleton
class ServerUrlInterceptor @Inject constructor(
    private val config: ServerConfigStore,
) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val request = chain.request()
        val base = config.currentBaseUrl.toHttpUrlOrNull()
            ?: return chain.proceed(request)
        val path = request.url.encodedPath.trimStart('/')
        val builder = if (path == "health") {
            base.newBuilder().encodedPath("/health")
        } else {
            base.newBuilder().encodedPath(base.encodedPath + path)
        }
        request.url.encodedQuery?.let(builder::encodedQuery)
        val rewritten = request.newBuilder().url(builder.build()).build()
        return chain.proceed(rewritten)
    }
}