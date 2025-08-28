import { Injectable, OnModuleDestroy } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { connect, NatsConnection } from 'nats';

@Injectable()
export class NatsConfig implements OnModuleDestroy {
    private nc: NatsConnection;

    constructor(private configService: ConfigService) { }

    async onModuleInit() {
        const servers = this.configService.get('NATS_SERVERS', 'nats://localhost:4222');
        this.nc = await connect({ servers: servers.split(',') });
    }

    async onModuleDestroy() {
        await this.nc.drain();
        await this.nc.close();
    }

    getConnection(): NatsConnection {
        return this.nc;
    }
}
