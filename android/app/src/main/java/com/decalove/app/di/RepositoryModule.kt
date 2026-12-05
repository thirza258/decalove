package com.decalove.app.di

import com.decalove.app.data.repository.StoryRepositoryImpl
import com.decalove.app.domain.repository.StoryRepository
import dagger.Binds
import dagger.Module
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
abstract class RepositoryModule {
    @Binds
    @Singleton
    abstract fun storyRepository(impl: StoryRepositoryImpl): StoryRepository
}