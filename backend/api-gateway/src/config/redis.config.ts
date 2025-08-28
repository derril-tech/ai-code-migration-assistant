import { Injectable, OnModuleDestroy } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { createClient, RedisClientType } from 'redis';

@Injectable()
export class RedisConfig implements OnModuleDestroy {
    private client: RedisClientType;

    constructor(private configService: ConfigService) {
        this.client = createClient({
            url: this.configService.get('REDIS_URL', 'redis://localhost:6379'),
        });

        this.client.on('error', (err) => console.error('Redis Client Error', err));
    }

    async onModuleInit() {
        await this.client.connect();
    }

    async onModuleDestroy() {
        await this.client.disconnect();
    }

    getClient(): RedisClientType {
        return this.client;
    }
}
