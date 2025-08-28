import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { PlansController } from './controllers/plans.controller';
import { PlansService } from './services/plans.service';
import { Plan } from '../entities/plan.entity';
import { Project } from '../entities/project.entity';
import { User } from '../entities/user.entity';
import { NatsConfig } from '../config/nats.config';

@Module({
    imports: [
        TypeOrmModule.forFeature([Plan, Project, User]),
    ],
    controllers: [PlansController],
    providers: [PlansService, NatsConfig],
    exports: [PlansService],
})
export class PlansModule { }
