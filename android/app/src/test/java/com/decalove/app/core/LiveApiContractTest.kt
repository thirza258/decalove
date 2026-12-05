package com.decalove.app.core

import com.decalove.app.core.network.DecaLoveApi
import com.decalove.app.core.network.ServerConfigStore
import com.decalove.app.core.network.ServerUrlInterceptor
import com.decalove.app.core.network.dto.NewGameRequestDto
import com.decalove.app.core.network.dto.SkipRequestDto
import com.decalove.app.data.mapper.toDomain
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory

/**
 * Optional contract check against a real, local DecaLove API. It is skipped unless
 * `DECALOVE_API_TEST_URL` is set (for example
 * `http://127.0.0.1:8001/api/v1/`), so the normal JVM suite stays hermetic.
 *
 * It creates one save, advances only the authored opening, and deletes it again. It
 * deliberately never asks for a generated batch, so a run costs no model call.
 */
class LiveApiContractTest {
    private lateinit var api: DecaLoveApi
    private var enabled = false

    @Before
    fun setUp() {
        val base = System.getenv("DECALOVE_API_TEST_URL").orEmpty()
        enabled = base.isNotBlank()
        assumeTrue("Set DECALOVE_API_TEST_URL to run the live contract test", enabled)
        val config = mockk<ServerConfigStore>()
        every { config.currentBaseUrl } returns base
        val json = Json {
            ignoreUnknownKeys = true
            explicitNulls = false
            coerceInputValues = true
        }
        api = Retrofit.Builder()
            .baseUrl("http://localhost/")
            .client(OkHttpClient.Builder().addInterceptor(ServerUrlInterceptor(config)).build())
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(DecaLoveApi::class.java)
    }

    @Test
    fun `live engine speaks the schema this app was built against`() = runBlocking {
        val health = api.health()
        assertEquals("healthy", health.status)

        val world = api.world().toDomain()
        assertTrue(world.characters.isNotEmpty())
        assertTrue(world.characters.all { it.personality.isNotBlank() })
        assertTrue(world.characters.all { "secret" !in it.toString() })

        val created = api.createGame(NewGameRequestDto(playerName = "Android contract test"))
        assertEquals(-1, created.currentStepIndex)
        assertTrue(created.totalSteps >= 20)
        assertNotNull(created.lastPlayedAt)
        assertNotNull(created.updatedAt)

        val skipped = api.skip(created.gameId, SkipRequestDto(19))
        assertEquals(19, skipped.currentStepIndex)
        assertEquals(0, skipped.queueDepth)
        assertEquals("library", skipped.world.location)

        api.deleteGame(created.gameId)
        Unit
    }
}