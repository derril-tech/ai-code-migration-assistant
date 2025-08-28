import { Module } from '@nestjs/common';
import { ConfigModule } from '@nestjs/config';
import { ThrottlerModule } from '@nestjs/throttler';
import { TypeOrmModule } from '@nestjs/typeorm';
import { ProjectsModule } from './projects/projects.module';
import { PlansModule } from './plans/plans.module';
import { CodemodsModule } from './codemods/codemods.module';
import { BuildsModule } from './builds/builds.module';
import { PullRequestsModule } from './pull-requests/pull-requests.module';
import { ReportsModule } from './reports/reports.module';
import { AuthModule } from './auth/auth.module';
import { DatabaseConfig } from './config/database.config';
import { RedisConfig } from './config/redis.config';
import { NatsConfig } from './config/nats.config';

@Module({
    imports: [
        ConfigModule.forRoot({
            isGlobal: true,
            envFilePath: ['.env.local', '.env'],
        }),
        ThrottlerModule.forRoot([
            {
                ttl: 60000, // 1 minute
                limit: 100, // requests per ttl
            },
        ]),
        TypeOrmModule.forRootAsync({
            useClass: DatabaseConfig,
        }),
        ProjectsModule,
        PlansModule,
        CodemodsModule,
        BuildsModule,
        PullRequestsModule,
        ReportsModule,
        AuthModule,
    ],
    providers: [RedisConfig, NatsConfig],
})
export class AppModule { }
