package com.decalove.app.core

import com.decalove.app.core.network.DecaLoveApi
import com.decalove.app.core.network.ServerConfigStore
import com.decalove.app.core.network.ServerUrlInterceptor
import com.decalove.app.core.network.dto.StoryStepDto
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory

class ApiClientTest {
    private lateinit var server: MockWebServer
    private lateinit var api: DecaLoveApi

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
        val config = mockk<ServerConfigStore>()
        every { config.currentBaseUrl } returns server.url("/api/v1/").toString()

        val client = OkHttpClient.Builder()
            .addInterceptor(ServerUrlInterceptor(config))
            .build()
        val json = Json {
            ignoreUnknownKeys = true
            explicitNulls = false
            coerceInputValues = true
        }
        api = Retrofit.Builder()
            .baseUrl("http://localhost/")
            .client(client)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(DecaLoveApi::class.java)
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    @Test
    fun `health is rewritten to the server root, outside the api prefix`() = runBlocking {
        server.enqueue(json("""{"status":"healthy","narrative":"scripted","storage":"memory"}"""))

        val health = api.health()

        assertEquals("healthy", health.status)
        assertEquals("scripted", health.narrative)
        val request = server.takeRequest()
        assertEquals("/health", request.path)
    }

    @Test
    fun `game calls use the configured api prefix`() = runBlocking {
        server.enqueue(
            json(
                """
                {
                  "game_id":"abc",
                  "world_id":"highschool_romance",
                  "player":{"name":"Kai","pronouns":"he/him"},
                  "world":{"location":"classroom","day":3},
                  "characters":{},
                  "current_step_index":-1,
                  "queue_depth":20,
                  "awaiting_player":false,
                  "ended":false,
                  "total_steps":20
                }
                """.trimIndent(),
            ),
        )

        val game = api.game("abc")

        assertEquals("abc", game.gameId)
        assertEquals("Kai", game.player.name)
        assertEquals(20, game.queueDepth)
        val request = server.takeRequest()
        assertEquals("/api/v1/games/abc", request.path)
    }

    @Test
    fun `batch request carries wait and replay cursor and parses steps`() = runBlocking {
        server.enqueue(
            json(
                """
                {
                  "status":"ready",
                  "batch_id":"b1",
                  "queue_depth":18,
                  "retry_after_ms":700,
                  "ambience":["Dust in the light."],
                  "steps":[
                    {
                      "step_id":"step_00020",
                      "index":20,
                      "batch_id":"b1",
                      "type":"dialogue",
                      "location":"library",
                      "characters":["aiko"],
                      "dialogue":{"speaker":"aiko","text":"You came."},
                      "next_choices":[],
                      "relationship_changes":{"aiko":{"affection":2}},
                      "emotion":{"aiko":"happy"},
                      "visual":{"background":"library","character":"aiko","expression":"happy"},
                      "background_asset":{"cache_key":"bg","status":"unavailable","asset_id":null,"url":null},
                      "character_asset":{"cache_key":"sp","status":"unavailable","asset_id":null,"url":null},
                      "fallback":false
                    }
                  ]
                }
                """.trimIndent(),
            ),
        )

        val batch = api.batch("abc", limit = 20, waitMs = 4_000, afterIndex = 19)

        assertEquals(1, batch.steps.size)
        val step = batch.steps.single()
        assertEquals("step_00020", step.stepId)
        assertEquals("You came.", step.dialogue?.text)
        assertEquals(2, step.relationshipChanges["aiko"]?.affection)
        val request = server.takeRequest()
        assertTrue(request.path!!.startsWith("/api/v1/games/abc/steps/batch?"))
        assertTrue(request.path!!.contains("wait_ms=4000"))
        assertTrue(request.path!!.contains("after_index=19"))
    }

    @Test
    fun `unknown wire fields do not break an older app`() {
        val json = Json { ignoreUnknownKeys = true }
        val step = json.decodeFromString(
            StoryStepDto.serializer(),
            """
            {
              "step_id":"s","index":1,"batch_id":"b","type":"narration",
              "location":"classroom","characters":[],
              "next_choices":[],"future_field":{"nested":true}
            }
            """.trimIndent(),
        )
        assertEquals("s", step.stepId)
        assertEquals("narration", step.type)
    }

    private fun json(body: String): MockResponse = MockResponse()
        .setResponseCode(200)
        .setHeader("Content-Type", "application/json")
        .setBody(body)
}