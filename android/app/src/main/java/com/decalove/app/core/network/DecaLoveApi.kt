package com.decalove.app.core.network

import com.decalove.app.core.network.dto.AcceptedDto
import com.decalove.app.core.network.dto.ActionRequestDto
import com.decalove.app.core.network.dto.ChoiceRequestDto
import com.decalove.app.core.network.dto.GameStateDto
import com.decalove.app.core.network.dto.HealthDto
import com.decalove.app.core.network.dto.NewGameRequestDto
import com.decalove.app.core.network.dto.SkipRequestDto
import com.decalove.app.core.network.dto.StepsBatchDto
import com.decalove.app.core.network.dto.WorldDto
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.Response
import retrofit2.http.Query

/**
 * Paths are deliberately relative. ServerUrlInterceptor joins them to the configured
 * `/api/v1/` base, which is what makes the development server switchable at runtime.
 */
interface DecaLoveApi {
    @GET("health")
    suspend fun health(): HealthDto

    @GET("worlds")
    suspend fun world(): WorldDto

    @POST("games")
    suspend fun createGame(@Body request: NewGameRequestDto): GameStateDto

    @GET("games")
    suspend fun listGames(@Query("limit") limit: Int = 50): List<String>

    @GET("games/{gameId}")
    suspend fun game(@Path("gameId") gameId: String): GameStateDto

    @DELETE("games/{gameId}")
    suspend fun deleteGame(@Path("gameId") gameId: String): Response<Unit>

    @GET("games/{gameId}/steps/batch")
    suspend fun batch(
        @Path("gameId") gameId: String,
        @Query("limit") limit: Int = 20,
        @Query("wait_ms") waitMs: Int = 0,
        @Query("after_index") afterIndex: Int? = null,
    ): StepsBatchDto

    @GET("games/{gameId}/steps/next")
    suspend fun nextStep(
        @Path("gameId") gameId: String,
        @Query("wait_ms") waitMs: Int = 0,
    ): com.decalove.app.core.network.dto.NextStepDto

    @POST("games/{gameId}/actions")
    suspend fun action(
        @Path("gameId") gameId: String,
        @Body request: ActionRequestDto,
    ): AcceptedDto

    @POST("games/{gameId}/choices")
    suspend fun choice(
        @Path("gameId") gameId: String,
        @Body request: ChoiceRequestDto,
    ): AcceptedDto

    @POST("games/{gameId}/skip")
    suspend fun skip(
        @Path("gameId") gameId: String,
        @Body request: SkipRequestDto,
    ): GameStateDto

    @POST("games/{gameId}/generation/retry")
    suspend fun retryGeneration(@Path("gameId") gameId: String): AcceptedDto
}