package com.decalove.app.core.common

sealed interface AppResult<out T> {
    data class Success<T>(val data: T) : AppResult<T>
    data class Failure(val error: AppError) : AppResult<Nothing>
}

sealed class AppError(
    message: String,
    cause: Throwable? = null,
) : Exception(message, cause) {
    data object Network : AppError("The story service could not be reached.")
    data object Timeout : AppError("The story service took too long to answer.")
    data object Protocol : AppError("The story service sent an unexpected response.")
    data object NotFound : AppError("This story has closed.")
    data object Conflict : AppError("That choice was already taken.")
    data object Unauthorized : AppError("This build is not allowed to reach that server.")
    data class Http(val code: Int, val detail: String?) :
        AppError(detail?.takeIf { it.isNotBlank() } ?: "The story service answered with $code.")
    data class Unexpected(val throwable: Throwable) :
        AppError("Something went wrong while reading the story.", throwable)

    val recoverable: Boolean
        get() = when (this) {
            Network, Timeout, is Unexpected -> true
            is Http -> code >= 500 || code == 408 || code == 429
            else -> false
        }

    val isOffline: Boolean
        get() = this is Network || this is Timeout
}

inline fun <T, R> AppResult<T>.map(transform: (T) -> R): AppResult<R> = when (this) {
    is AppResult.Success -> AppResult.Success(transform(data))
    is AppResult.Failure -> this
}

fun <T> AppResult<T>.getOrNull(): T? = (this as? AppResult.Success)?.data

fun <T> AppResult<T>.errorOrNull(): AppError? = (this as? AppResult.Failure)?.error