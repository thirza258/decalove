package com.decalove.app.core

import com.decalove.app.core.network.ServerUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ServerUrlTest {
    @Test
    fun `normalises a host into the api prefix`() {
        assertEquals(
            "https://api.example.com/api/v1/",
            ServerUrl.normalize("api.example.com"),
        )
        assertEquals(
            "http://10.0.2.2:8000/api/v1/",
            ServerUrl.normalize("http://10.0.2.2:8000"),
        )
        assertEquals(
            "https://api.example.com/api/v1/",
            ServerUrl.normalize("https://api.example.com/api/v1"),
        )
    }

    @Test
    fun `rejects credentials queries fragments and blanks`() {
        assertNull(ServerUrl.normalize(""))
        assertNull(ServerUrl.normalize("http://user:pass@api.example.com/api/v1/"))
        assertNull(ServerUrl.normalize("https://api.example.com/api/v1/?token=abc"))
        assertNull(ServerUrl.normalize("https://api.example.com/api/v1/#frag"))
    }

    @Test
    fun `resolves both proxy paths and relative static art`() {
        val base = "https://api.example.com/api/v1/"
        assertEquals(
            "https://api.example.com/api/v1/assets/abc/view",
            ServerUrl.resolve(base, "/api/v1/assets/abc/view"),
        )
        assertEquals(
            "https://api.example.com/api/v1/static/images/bg/library.png",
            ServerUrl.resolve(base, "static/images/bg/library.png"),
        )
        assertEquals(
            "https://api.example.com/api/v1/static/images/bg/",
            ServerUrl.resolve(base, "static/images/bg/"),
        )
        assertEquals(
            "https://images.example.com/a.png",
            ServerUrl.resolve(base, "https://images.example.com/a.png"),
        )
    }

    @Test
    fun `does not turn a non-http absolute string into an external request`() {
        assertEquals(
            "https://api.example.com/api/v1/javascript:alert(1)",
            ServerUrl.resolve("https://api.example.com/api/v1/", "javascript:alert(1)"),
        )
        assertNull(ServerUrl.resolve("https://api.example.com/api/v1/", "file:///etc/passwd"))
    }

    @Test
    fun `reports the origin without the api path`() {
        assertEquals(
            "https://api.example.com:8443",
            ServerUrl.origin("https://api.example.com:8443/api/v1/"),
        )
    }
}