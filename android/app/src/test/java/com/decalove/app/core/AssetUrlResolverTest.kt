package com.decalove.app.core

import com.decalove.app.core.network.AssetUrlResolver
import com.decalove.app.core.network.ServerConfigStore
import com.decalove.app.domain.model.AssetRef
import com.decalove.app.domain.model.AssetStatus
import io.mockk.every
import io.mockk.mockk
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class AssetUrlResolverTest {
    private val config = mockk<ServerConfigStore>().also {
        every { it.currentBaseUrl } returns "https://api.example.com/api/v1/"
    }
    private val resolver = AssetUrlResolver(config)

    @Test
    fun `ready assets always use the api proxy, even if the store url is elsewhere`() {
        val ref = AssetRef(
            cacheKey = "sprite",
            status = AssetStatus.READY,
            assetId = "deadbeef",
            url = "https://attacker.example/track.png",
        )
        assertEquals(
            "https://api.example.com/api/v1/assets/deadbeef/view",
            resolver.resolve(ref),
        )
    }

    @Test
    fun `an external url without an asset id is rejected`() {
        val ref = AssetRef(
            cacheKey = "sprite",
            status = AssetStatus.READY,
            assetId = null,
            url = "https://attacker.example/track.png",
        )
        assertNull(resolver.resolve(ref))
    }

    @Test
    fun `pending and unavailable assets never resolve`() {
        val ref = AssetRef("x", AssetStatus.PENDING, "deadbeef", null)
        assertNull(resolver.resolve(ref))
    }

    @Test
    fun `invalid asset ids cannot escape the proxy path`() {
        val ref = AssetRef("x", AssetStatus.READY, "../../etc/passwd", null)
        assertNull(resolver.resolve(ref))
    }
}
